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

if __name__ == "__main__":
    unittest.main()
