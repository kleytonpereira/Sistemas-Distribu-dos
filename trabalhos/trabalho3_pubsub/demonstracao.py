import contextlib
import io
import os
import tempfile
import time

from comum.pubsub import Broker
from trabalho3_pubsub.cliente_base import ClienteComBroker
from trabalho3_pubsub.servidor import montar

def titulo(texto: str) -> None:
    print(f"\n\033[1;34m=== {texto} ===\033[0m")

def aguardar(condicao, limite: float = 5.0) -> bool:
    fim = time.time() + limite
    while time.time() < fim:
        if condicao():
            return True
        time.sleep(0.05)
    return False

def tabela_do_broker(painel) -> None:
    for a in painel.assinantes():
        estado = "online " if a["conectado"] else "OFFLINE"
        print(f"    {a['cliente']:<10} {estado}  pendentes: {a['pendentes']}  "
              f"assina: {', '.join(a['padroes'])}")

def main() -> None:
    pasta = tempfile.mkdtemp(prefix="broker_")
    banco = os.path.join(pasta, "broker.db")

    broker = Broker(porta=0, caminho_db=banco, registrar_log=False)
    broker.iniciar_em_thread()
    porta_broker = broker.porta

    servidor, publicador = montar(porta=0, duracao=300, porta_broker=porta_broker,
                                  registrar_log=False)
    servidor.iniciar_em_thread()
    time.sleep(0.3)

    def novo_cliente(login: str, senha: str) -> ClienteComBroker:
        cliente = ClienteComBroker(login, senha, porta=servidor.porta,
                                   porta_broker=porta_broker)
        with contextlib.redirect_stdout(io.StringIO()):
            cliente.entrar()
        papel = "ADMIN" if cliente.e_admin else "ELEITOR"
        print(f"  {login} entrou como {papel}; fila duravel '{login}' no broker")
        return cliente

    titulo("Topologia: quem conhece quem")
    print(f"  broker   : 127.0.0.1:{porta_broker}  (filas duraveis em {banco})")
    print(f"  servidor : 127.0.0.1:{servidor.porta} (RMI: login, votar, apurar)")
    print(f"  o servidor publica em {publicador.cliente.host}:{publicador.cliente.porta} "
          "e nao tem endereco de nenhum cliente")
    print("  o cliente assina no broker e nao tem endereco do servidor para receber eventos")

    titulo("Entram dois eleitores e o administrador")
    kleyton = novo_cliente("kleyton", "123")
    mariana = novo_cliente("mariana", "123")
    admin = novo_cliente("admin", "admin")

    titulo("DESACOPLAMENTO ESPACIAL: o servidor publica sem saber quem ouve")
    print("  no T2 o painel guardava uma referencia por cliente (registrar_receptor).")
    print("  agora o painel so' tem 'publicar'; quem assina e' assunto do broker:\n")
    tabela_do_broker(admin.painel)
    print("\n  admin publica uma nota:")
    admin.painel.publicar("ALERTA", "Faltam 5 minutos!", admin.nome)
    aguardar(lambda: kleyton.recebidas and mariana.recebidas and admin.recebidas)
    time.sleep(0.4)
    print()

    titulo("Voto vira evento (anonimo): o admin acompanha em tempo real")
    kleyton.sessao.votar(13)
    aguardar(lambda: admin.eventos_de_voto)
    time.sleep(0.4)
    print()

    titulo("DESACOPLAMENTO TEMPORAL: mariana cai e o servidor segue operando")
    mariana.desconectar_do_broker()
    time.sleep(0.4)
    print("  mariana esta offline. O admin publica duas notas:\n")
    admin.painel.publicar("NOTIFICACAO", "Parcial divulgada no mural.", admin.nome)
    admin.painel.publicar("ATUALIZACAO", "Regras do segundo turno publicadas.", admin.nome)
    time.sleep(0.6)
    print("\n  -> o servidor respondeu normalmente; nenhum erro, nenhum ouvinte removido.\n")
    tabela_do_broker(admin.painel)

    print("\n  mariana volta (mesmo login = mesma fila duravel):")
    mariana = novo_cliente("mariana", "123")
    aguardar(lambda: len(mariana.recebidas) >= 2)
    time.sleep(0.4)
    print()

    titulo("FALHA DO BROKER: o servidor guarda localmente e entrega quando ele voltar")
    broker.parar()
    aguardar(lambda: not publicador.cliente.conectado)
    print("  broker derrubado. O admin ainda consegue publicar via servidor:")
    admin.painel.publicar("ALERTA", "Escrita durante a queda do broker.", admin.nome)
    print(f"  -> mensagens na fila local do servidor: {publicador.pendentes_locais}")

    print("\n  broker volta (mesmo banco, mesma porta):")
    broker = Broker(porta=porta_broker, caminho_db=banco, registrar_log=False)
    broker.iniciar_em_thread()
    publicador.aguardar_envio(8.0)
    aguardar(lambda: len(kleyton.recebidas) >= 2 and len(mariana.recebidas) >= 3, 8.0)
    time.sleep(0.6)
    print(f"\n  -> fila local do servidor: {publicador.pendentes_locais}")

    titulo("Resumo")
    print(f"  kleyton recebeu {len(kleyton.recebidas)} nota(s)")
    print(f"  mariana recebeu {len(mariana.recebidas)} nota(s) (2 retidas enquanto offline)")
    print(f"  admin viu {len(admin.eventos_de_voto)} evento(s) de voto")

    for cliente in (kleyton, mariana, admin):
        cliente.sair()
    servidor.parar()
    publicador.fechar()
    broker.parar()

if __name__ == "__main__":
    main()
