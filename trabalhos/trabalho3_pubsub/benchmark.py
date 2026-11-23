import os
import socket
import statistics
import tempfile
import threading
import time
from typing import Callable, List, Tuple

from comum.pubsub import Broker, ClientePubSub
from comum.sockets import ServidorTCP, enviar_mensagem, receber_mensagem

AQUECIMENTO = 30
MENSAGENS_LATENCIA = 300
MENSAGENS_VAZAO = 1500
REPETICOES = 5
CORPO = {"tipo": "ALERTA", "mensagem": "[admin] Faltam 5 minutos para o fim da votacao!"}

class Cenario:
    nome = ""

    def preparar(self, assinantes: int, ao_chegar: Callable[[], None]) -> None:
        raise NotImplementedError

    def publicar(self) -> None:
        raise NotImplementedError

    def encerrar(self) -> None:
        raise NotImplementedError

class Direto(Cenario):
    nome = "direto (TCP ponto a ponto, sem intermediario)"

    def preparar(self, assinantes, ao_chegar):
        self._servidores = []
        self._conexoes: List[socket.socket] = []

        def tratar(conexao, _endereco):
            while receber_mensagem(conexao) is not None:
                ao_chegar()

        for _ in range(assinantes):
            servidor = ServidorTCP(0, tratar, host="127.0.0.1", nome="receptor")
            servidor.iniciar_em_thread()
            self._servidores.append(servidor)
            self._conexoes.append(socket.create_connection(("127.0.0.1", servidor.porta)))

    def publicar(self):
        for conexao in self._conexoes:
            enviar_mensagem(conexao, {"corpo": CORPO})

    def encerrar(self):
        for conexao in self._conexoes:
            conexao.close()
        for servidor in self._servidores:
            servidor.parar()

class ViaBroker(Cenario):
    def __init__(self, persistente: bool) -> None:
        self._persistente = persistente
        self.nome = ("broker com SQLite em disco (duravel)" if persistente
                     else "broker em memoria (sem persistencia)")

    def preparar(self, assinantes, ao_chegar):
        self._pasta = tempfile.TemporaryDirectory()
        caminho = os.path.join(self._pasta.name, "b.db") if self._persistente else ":memory:"
        self._broker = Broker(porta=0, caminho_db=caminho, registrar_log=False)
        self._broker.iniciar_em_thread()

        self._assinantes = []
        for i in range(assinantes):
            cliente = ClientePubSub(f"ass{i}", "127.0.0.1", self._broker.porta)
            cliente.assinar("notas.*", lambda _evento: ao_chegar())
            cliente.conectar()
            self._assinantes.append(cliente)

        self._publicador = ClientePubSub("pub", "127.0.0.1", self._broker.porta).conectar()

    def publicar(self):
        self._publicador.publicar("notas.ALERTA", CORPO)

    def encerrar(self):
        self._publicador.fechar()
        for cliente in self._assinantes:
            cliente.fechar()
        self._broker.parar()
        self._pasta.cleanup()

def medir(cenario: Cenario, assinantes: int) -> Tuple[float, float, float]:
    recebidas = threading.Semaphore(0)
    cenario.preparar(assinantes, recebidas.release)
    try:
        for _ in range(AQUECIMENTO):
            cenario.publicar()
            for _ in range(assinantes):
                recebidas.acquire()

        latencias = []
        for _ in range(MENSAGENS_LATENCIA):
            inicio = time.perf_counter()
            cenario.publicar()
            for _ in range(assinantes):
                recebidas.acquire()
            latencias.append((time.perf_counter() - inicio) * 1000)

        inicio = time.perf_counter()
        for _ in range(MENSAGENS_VAZAO):
            cenario.publicar()
        for _ in range(MENSAGENS_VAZAO * assinantes):
            recebidas.acquire()
        vazao = MENSAGENS_VAZAO / (time.perf_counter() - inicio)
    finally:
        cenario.encerrar()

    latencias.sort()
    return statistics.median(latencias), latencias[int(len(latencias) * 0.95) - 1], vazao

def faixa(valores: List[float]) -> str:
    return f"{statistics.median(valores):.2f} ({min(valores):.2f}-{max(valores):.2f})"

def main() -> None:
    cenarios = [Direto(), ViaBroker(persistente=False), ViaBroker(persistente=True)]
    print(f"{MENSAGENS_LATENCIA} mensagens para latencia, {MENSAGENS_VAZAO} para vazao, "
          f"{REPETICOES} rodadas por linha, localhost, uma maquina.")
    print("Valores: mediana das rodadas (menor-maior entre rodadas).\n")
    print(f"{'cenario':<46} {'assin.':>6} {'lat. mediana (ms)':>22} {'lat. p95 (ms)':>20} {'msg/s':>8}")
    for assinantes in (1, 5):
        for cenario in cenarios:
            rodadas = [medir(cenario, assinantes) for _ in range(REPETICOES)]
            medianas, p95s, vazoes = zip(*rodadas)
            print(f"{cenario.nome:<46} {assinantes:>6} {faixa(list(medianas)):>22} "
                  f"{faixa(list(p95s)):>20} {statistics.median(vazoes):>8.0f}")
        print()

if __name__ == "__main__":
    main()
