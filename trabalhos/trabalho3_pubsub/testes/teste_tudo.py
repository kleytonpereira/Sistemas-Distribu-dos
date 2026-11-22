import contextlib
import io
import os
import tempfile
import threading
import time
import unittest

from comum.pubsub import (
    Armazenamento,
    Broker,
    ClientePubSub,
    ErroPubSub,
    PublicadorComFila,
    casa,
    validar_padrao,
    validar_topico,
)
from comum.rmi import ErroRemotoRMI
from trabalho3_pubsub.cliente_base import ClienteComBroker
from trabalho3_pubsub.objetos_remotos import PainelPubSub
from trabalho3_pubsub.servidor import montar

def aguardar(condicao, limite: float = 3.0) -> bool:
    fim = time.time() + limite
    while time.time() < fim:
        if condicao():
            return True
        time.sleep(0.02)
    return bool(condicao())

class Coletor:
    def __init__(self) -> None:
        self.eventos = []
        self._trava = threading.Lock()

    def __call__(self, evento) -> None:
        with self._trava:
            self.eventos.append(evento)

    def corpos(self):
        with self._trava:
            return [e.corpo for e in self.eventos]

class TesteTopicos(unittest.TestCase):
    def teste_casamento(self):
        self.assertTrue(casa("notas.*", "notas.ALERTA"))
        self.assertFalse(casa("notas.*", "notas.a.b"))
        self.assertTrue(casa("notas.#", "notas.a.b"))
        self.assertTrue(casa("#", "qualquer.coisa"))
        self.assertTrue(casa("votacao.voto", "votacao.voto"))
        self.assertFalse(casa("votacao.voto", "votacao.votos"))

    def teste_validacao(self):
        with self.assertRaises(ErroPubSub):
            validar_topico("notas.*")
        with self.assertRaises(ErroPubSub):
            validar_topico("com espaco")
        with self.assertRaises(ErroPubSub):
            validar_padrao("a#")

class TesteArmazenamento(unittest.TestCase):
    def teste_sobrevive_ao_reinicio(self):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, "b.db")
            a = Armazenamento(caminho)
            a.adicionar_assinatura("ana", "notas.*")
            e = a.reter("notas.ALERTA", {"m": "acentuação"}, ["ana"])
            a.fechar()

            b = Armazenamento(caminho)
            self.assertEqual(b.todas_assinaturas(), {"ana": ["notas.*"]})
            self.assertEqual(b.pendentes("ana")[0].corpo, {"m": "acentuação"})
            b.confirmar("ana", e.id)
            self.assertEqual(b.contar_pendentes("ana"), 0)
            b.fechar()

class BaseBroker(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory()
        self.caminho_db = os.path.join(self._pasta.name, "broker.db")
        self.broker = Broker(porta=0, caminho_db=self.caminho_db, registrar_log=False)
        self.broker.iniciar_em_thread()
        self.porta = self.broker.porta
        self._clientes = []

    def tearDown(self):
        for cliente in self._clientes:
            cliente.fechar()
        self.broker.parar()
        self._pasta.cleanup()

    def novo(self, nome: str, **opcoes) -> ClientePubSub:
        cliente = ClientePubSub(nome, "127.0.0.1", self.porta, intervalo=0.1, **opcoes)
        self._clientes.append(cliente)
        return cliente

class TesteBroker(BaseBroker):
    def teste_entrega_a_assinante_conectado(self):
        coletor = Coletor()
        ana = self.novo("ana")
        ana.assinar("notas.*", coletor)
        ana.conectar()

        pub = self.novo("pub").conectar()
        resposta = pub.publicar("notas.ALERTA", {"m": "oi"})

        self.assertEqual(resposta["entregues"], 1)
        self.assertTrue(aguardar(lambda: len(coletor.eventos) == 1))
        self.assertEqual(coletor.eventos[0].topico, "notas.ALERTA")
        self.assertFalse(coletor.eventos[0].reentrega)

    def teste_publicador_nao_conhece_o_assinante(self):
        coletor = Coletor()
        ana = self.novo("ana")
        ana.assinar("notas.*", coletor)
        ana.conectar()

        pub = self.novo("pub").conectar()
        self.assertFalse(hasattr(pub, "_destinos"))
        pub.publicar("notas.NOTIFICACAO", {"n": 1})
        self.assertTrue(aguardar(lambda: coletor.corpos() == [{"n": 1}]))

    def teste_evento_sem_assinante_e_descartado(self):
        pub = self.novo("pub").conectar()
        resposta = pub.publicar("ninguem.ouve", {})
        self.assertIsNone(resposta["id"])
        self.assertEqual((resposta["entregues"], resposta["retidos"]), (0, 0))

    def teste_ack_esvazia_a_fila(self):
        coletor = Coletor()
        ana = self.novo("ana")
        ana.assinar("#", coletor)
        ana.conectar()
        self.novo("pub").conectar().publicar("a.b", {"x": 1})

        self.assertTrue(aguardar(lambda: self.broker.armazenamento.contar_pendentes("ana") == 0))

    def teste_dois_padroes_que_casam_geram_uma_unica_entrega(self):
        por_notas, por_tudo = Coletor(), Coletor()
        ana = self.novo("ana")
        ana.assinar("notas.*", por_notas)
        ana.assinar("#", por_tudo)
        ana.conectar()

        resposta = self.novo("pub").conectar().publicar("notas.ALERTA", {"k": 1})

        self.assertEqual(resposta["entregues"], 1)
        self.assertTrue(aguardar(lambda: len(por_notas.eventos) == 1))
        self.assertTrue(aguardar(lambda: len(por_tudo.eventos) == 1))
        self.assertTrue(aguardar(lambda: self.broker.armazenamento.contar_pendentes("ana") == 0))

    def teste_filtro_por_padrao(self):
        notas, votos = Coletor(), Coletor()
        ana = self.novo("ana")
        ana.assinar("notas.*", notas)
        ana.assinar("votacao.#", votos)
        ana.conectar()

        pub = self.novo("pub").conectar()
        pub.publicar("notas.ALERTA", {"i": 1})
        pub.publicar("votacao.voto", {"i": 2})
        pub.publicar("outro.topico", {"i": 3})

        self.assertTrue(aguardar(lambda: notas.corpos() == [{"i": 1}]))
        self.assertTrue(aguardar(lambda: votos.corpos() == [{"i": 2}]))

class TesteDesacoplamentoTemporal(BaseBroker):
    def teste_assinante_offline_recebe_ao_voltar_na_ordem(self):
        coletor = Coletor()
        ana = self.novo("ana")
        ana.assinar("notas.*", coletor)
        ana.conectar()
        ana.fechar()
        self.assertTrue(aguardar(lambda: not self.broker.status()[0]["conectado"]))

        pub = self.novo("pub").conectar()
        for i in range(3):
            resposta = pub.publicar("notas.NOTIFICACAO", {"i": i})
            self.assertEqual((resposta["entregues"], resposta["retidos"]), (0, 1))
        self.assertEqual(self.broker.status()[0]["pendentes"], 3)

        volta = self.novo("ana")
        volta.assinar("notas.*", coletor)
        volta.conectar()

        self.assertTrue(aguardar(lambda: len(coletor.eventos) == 3))
        self.assertEqual(coletor.corpos(), [{"i": 0}, {"i": 1}, {"i": 2}])
        self.assertTrue(all(e.reentrega for e in coletor.eventos))
        self.assertTrue(aguardar(lambda: self.broker.armazenamento.contar_pendentes("ana") == 0))

    def teste_assinatura_e_duravel_sem_reassinar(self):
        ana = self.novo("ana")
        ana.assinar("notas.*", Coletor())
        ana.conectar()
        ana.fechar()

        self.novo("pub").conectar().publicar("notas.ALERTA", {"a": 1})

        coletor = Coletor()
        volta = self.novo("ana")
        volta.assinar("notas.*", coletor)
        volta.conectar()
        self.assertTrue(aguardar(lambda: coletor.corpos() == [{"a": 1}]))

    def teste_mesma_identidade_derruba_a_conexao_antiga(self):
        a1 = self.novo("ana", reconectar=False)
        a1.assinar("x.*", Coletor())
        a1.conectar()

        a2 = self.novo("ana", reconectar=False)
        a2.assinar("x.*", Coletor())
        a2.conectar()

        self.assertTrue(aguardar(lambda: not a1.conectado))
        self.assertTrue(a2.conectado)

class TesteFalhaDoBroker(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory()
        self.caminho_db = os.path.join(self._pasta.name, "broker.db")

    def tearDown(self):
        self._pasta.cleanup()

    def teste_reinicio_do_broker_preserva_fila_e_cliente_reconecta(self):
        broker = Broker(porta=0, caminho_db=self.caminho_db, registrar_log=False)
        broker.iniciar_em_thread()
        porta = broker.porta

        coletor = Coletor()
        ana = ClientePubSub("ana", "127.0.0.1", porta, intervalo=0.1)
        ana.assinar("notas.*", coletor)
        ana.conectar()
        ana.fechar()
        aguardar(lambda: not broker.status()[0]["conectado"])

        pub = ClientePubSub("pub", "127.0.0.1", porta).conectar()
        pub.publicar("notas.ALERTA", {"antes": True})
        pub.fechar()

        broker.parar()

        broker = Broker(porta=porta, caminho_db=self.caminho_db, registrar_log=False)
        broker.iniciar_em_thread()
        try:
            self.assertEqual(broker.status()[0]["pendentes"], 1)
            ana2 = ClientePubSub("ana", "127.0.0.1", porta, intervalo=0.1)
            ana2.assinar("notas.*", coletor)
            ana2.conectar()
            self.assertTrue(aguardar(lambda: coletor.corpos() == [{"antes": True}]))
            ana2.fechar()
        finally:
            broker.parar()

    def teste_assinante_reconecta_sozinho_quando_o_broker_volta(self):
        broker = Broker(porta=0, caminho_db=self.caminho_db, registrar_log=False)
        broker.iniciar_em_thread()
        porta = broker.porta

        coletor = Coletor()
        ana = ClientePubSub("ana", "127.0.0.1", porta, intervalo=0.1)
        ana.assinar("notas.*", coletor)
        ana.conectar()

        broker.parar()
        self.assertTrue(aguardar(lambda: not ana.conectado))

        broker = Broker(porta=porta, caminho_db=self.caminho_db, registrar_log=False)
        broker.iniciar_em_thread()
        try:
            self.assertTrue(aguardar(lambda: ana.conectado, 5.0))
            pub = ClientePubSub("pub", "127.0.0.1", porta).conectar()
            pub.publicar("notas.ALERTA", {"depois": True})
            self.assertTrue(aguardar(lambda: coletor.corpos() == [{"depois": True}]))
            pub.fechar()
        finally:
            ana.fechar()
            broker.parar()

    def teste_publicador_com_fila_segura_as_mensagens_com_o_broker_fora(self):
        broker = Broker(porta=0, caminho_db=self.caminho_db, registrar_log=False)
        broker.iniciar_em_thread()
        porta = broker.porta

        coletor = Coletor()
        ana = ClientePubSub("ana", "127.0.0.1", porta, intervalo=0.1)
        ana.assinar("notas.*", coletor)
        ana.conectar()

        publicador = PublicadorComFila("servidor", "127.0.0.1", porta, intervalo=0.1)
        publicador.iniciar()
        self.assertTrue(publicador.cliente.esperar_conexao(2.0))

        broker.parar()
        aguardar(lambda: not publicador.cliente.conectado)

        publicador.publicar("notas.ALERTA", {"i": 1})
        publicador.publicar("notas.ALERTA", {"i": 2})
        time.sleep(0.3)
        self.assertEqual(publicador.pendentes_locais, 2)

        broker = Broker(porta=porta, caminho_db=self.caminho_db, registrar_log=False)
        broker.iniciar_em_thread()
        try:
            self.assertTrue(publicador.aguardar_envio(5.0))
            self.assertTrue(aguardar(lambda: coletor.corpos() == [{"i": 1}, {"i": 2}], 5.0))
        finally:
            publicador.fechar()
            ana.fechar()
            broker.parar()

class TesteSistemaDeVotacao(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory()
        self.caminho_db = os.path.join(self._pasta.name, "broker.db")
        self.broker = Broker(porta=0, caminho_db=self.caminho_db, registrar_log=False)
        self.broker.iniciar_em_thread()
        self.porta_broker = self.broker.porta

        self.servidor, self.publicador = montar(
            porta=0, duracao=300, porta_broker=self.porta_broker, registrar_log=False)
        self.servidor.iniciar_em_thread()
        self._clientes = []

    def tearDown(self):
        for cliente in self._clientes:
            cliente.sair()
        self.servidor.parar()
        self.publicador.fechar()
        self.broker.parar()
        self._pasta.cleanup()

    def online_no_broker(self, nome: str) -> bool:
        return any(c["cliente"] == nome and c["conectado"] for c in self.broker.status())

    def entrar(self, login: str, senha: str) -> ClienteComBroker:
        cliente = ClienteComBroker(login, senha, porta=self.servidor.porta,
                                   porta_broker=self.porta_broker, silencioso=True)
        self._clientes.append(cliente)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(cliente.entrar())
        return cliente

    def teste_nota_do_admin_chega_a_todos_os_eleitores(self):
        k = self.entrar("kleyton", "123")
        m = self.entrar("mariana", "123")
        admin = self.entrar("admin", "admin")

        admin.painel.publicar("ALERTA", "Faltam 5 minutos!", admin.nome)

        self.assertTrue(aguardar(lambda: len(k.recebidas) == 1 and len(m.recebidas) == 1))
        self.assertEqual(k.recebidas[0].tipo, "ALERTA")
        self.assertIn("Faltam 5 minutos!", m.recebidas[0].mensagem)

    def teste_servidor_nao_guarda_nenhum_receptor(self):
        self.assertNotIn("registrar_receptor", PainelPubSub.metodos_remotos())
        self.assertNotIn("inscritos", PainelPubSub.metodos_remotos())
        self.assertEqual(self.publicador.cliente.porta, self.porta_broker)

    def teste_tipo_de_nota_invalido_e_recusado_pelo_servidor(self):
        admin = self.entrar("admin", "admin")
        with self.assertRaises(ErroRemotoRMI):
            admin.painel.publicar("SPAM", "x", "admin")
        self.assertEqual(admin.painel.historico(), [])

    def teste_eleitor_offline_recebe_as_notas_ao_voltar(self):
        m = self.entrar("mariana", "123")
        admin = self.entrar("admin", "admin")
        m.desconectar_do_broker()
        self.assertTrue(aguardar(lambda: not self.online_no_broker("mariana")))

        admin.painel.publicar("NOTIFICACAO", "primeira", admin.nome)
        admin.painel.publicar("NOTIFICACAO", "segunda", admin.nome)

        situacao = {a["cliente"]: a for a in admin.painel.assinantes()}
        self.assertFalse(situacao["mariana"]["conectado"])
        self.assertEqual(situacao["mariana"]["pendentes"], 2)

        volta = self.entrar("mariana", "123")
        self.assertTrue(aguardar(lambda: len(volta.recebidas) == 2))
        self.assertIn("primeira", volta.recebidas[0].mensagem)
        self.assertIn("segunda", volta.recebidas[1].mensagem)

    def teste_voto_vira_evento_sem_identificar_o_eleitor(self):
        k = self.entrar("kleyton", "123")
        admin = self.entrar("admin", "admin")

        k.sessao.votar(13)

        self.assertTrue(aguardar(lambda: len(admin.eventos_de_voto) == 1))
        evento = admin.eventos_de_voto[0]
        self.assertEqual(evento["numero_candidato"], 13)
        self.assertEqual(evento["total_de_votos"], 1)
        self.assertNotIn("kleyton", str(evento))
        self.assertNotIn("0001", str(evento))

    def teste_voto_recusado_nao_gera_evento(self):
        k = self.entrar("kleyton", "123")
        admin = self.entrar("admin", "admin")
        k.sessao.votar(13)
        with self.assertRaises(ErroRemotoRMI):
            k.sessao.votar(22)
        time.sleep(0.3)
        self.assertEqual(len(admin.eventos_de_voto), 1)

    def teste_servidor_continua_publicando_com_o_broker_fora_do_ar(self):
        k = self.entrar("kleyton", "123")
        admin = self.entrar("admin", "admin")
        porta = self.broker.porta

        self.broker.parar()
        self.assertTrue(aguardar(lambda: not self.publicador.cliente.conectado))

        numero = admin.painel.publicar("ALERTA", "durante a queda", admin.nome)
        self.assertEqual(numero, 1)
        self.assertEqual(self.publicador.pendentes_locais, 1)
        self.assertEqual(k.recebidas, [])

        self.broker = Broker(porta=porta, caminho_db=self.caminho_db, registrar_log=False)
        self.broker.iniciar_em_thread()

        self.assertTrue(self.publicador.aguardar_envio(5.0))
        self.assertTrue(aguardar(lambda: len(k.recebidas) == 1, 5.0))
        self.assertIn("durante a queda", k.recebidas[0].mensagem)

if __name__ == "__main__":
    unittest.main()
