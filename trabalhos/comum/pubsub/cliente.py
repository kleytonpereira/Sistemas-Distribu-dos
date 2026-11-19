from __future__ import annotations

import collections
import socket
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

from comum.pubsub.mensagem import (
    ErroBrokerIndisponivel,
    ErroPubSub,
    Evento,
    casa,
    validar_padrao,
    validar_topico,
)
from comum.sockets.enquadramento import enviar_mensagem, receber_mensagem

Tratador = Callable[[Evento], None]

class ClientePubSub:
    def __init__(self, cliente_id: str, host: str = "127.0.0.1", porta: int = 9100,
                 reconectar: bool = True, intervalo: float = 0.5) -> None:
        self.cliente_id = cliente_id
        self.host = host
        self.porta = porta
        self._reconectar = reconectar
        self._intervalo = intervalo

        self._tratadores: Dict[str, List[Tratador]] = {}
        self._trava = threading.RLock()
        self._escrita = threading.Lock()
        self._sock: Optional[socket.socket] = None
        self._conectado = threading.Event()
        self._parar = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._proxima_req = 0
        self._espera: Dict[int, Dict[str, Any]] = {}

    @property
    def conectado(self) -> bool:
        return self._conectado.is_set()

    def iniciar(self) -> "ClientePubSub":
        if self._thread is None or not self._thread.is_alive():
            self._parar.clear()
            self._thread = threading.Thread(target=self._gerenciar, daemon=True)
            self._thread.start()
        return self

    def esperar_conexao(self, timeout: float = 3.0) -> bool:
        return self._conectado.wait(timeout)

    def conectar(self, timeout: float = 3.0) -> "ClientePubSub":
        self.iniciar()
        if not self.esperar_conexao(timeout):
            self.fechar()
            raise ErroBrokerIndisponivel(
                f"Broker inacessivel em {self.host}:{self.porta}.")
        return self

    def fechar(self) -> None:
        self._parar.set()
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.0)

    def __enter__(self) -> "ClientePubSub":
        return self.conectar()

    def __exit__(self, *_) -> None:
        self.fechar()

    def assinar(self, padrao: str, ao_receber: Tratador) -> None:
        validar_padrao(padrao)
        with self._trava:
            self._tratadores.setdefault(padrao, []).append(ao_receber)
        if self.conectado:
            self._requisitar({"op": "ASSINAR", "padrao": padrao})

    def cancelar(self, padrao: str) -> None:
        with self._trava:
            self._tratadores.pop(padrao, None)
        if self.conectado:
            self._requisitar({"op": "CANCELAR", "padrao": padrao})

    def publicar(self, topico: str, corpo: Dict[str, Any]) -> Dict[str, Any]:
        validar_topico(topico)
        if not isinstance(corpo, dict):
            raise ErroPubSub("O corpo do evento deve ser um dict.")
        return self._requisitar({"op": "PUBLICAR", "topico": topico, "corpo": corpo})

    def status(self) -> List[Dict[str, Any]]:
        return self._requisitar({"op": "STATUS"})["clientes"]

    def _gerenciar(self) -> None:
        while not self._parar.is_set():
            try:
                sock = socket.create_connection((self.host, self.porta), timeout=2.0)
                sock.settimeout(None)
            except OSError:
                if not self._reconectar:
                    return
                self._parar.wait(self._intervalo)
                continue

            self._sock = sock
            try:
                enviar_mensagem(sock, {"op": "CONECTAR", "cliente": self.cliente_id})
                self._ler(sock)
            except (OSError, ValueError):
                pass
            finally:
                self._conectado.clear()
                self._sock = None
                try:
                    sock.close()
                except OSError:
                    pass
                self._abandonar_requisicoes()

            if not self._reconectar:
                return
            self._parar.wait(self._intervalo)

    def _ler(self, sock: socket.socket) -> None:
        while True:
            quadro = receber_mensagem(sock)
            if quadro is None:
                return
            tipo = quadro.get("tipo")
            if tipo == "CONECTADO":
                self._sincronizar(sock, quadro.get("assinaturas", []))
                self._conectado.set()
            elif tipo == "ENTREGA":
                self._entregar(Evento.de_quadro(quadro))
            elif quadro.get("req") is not None:
                self._resolver(quadro)

    def _sincronizar(self, sock: socket.socket, no_broker: List[str]) -> None:
        with self._trava:
            faltando = [p for p in self._tratadores if p not in no_broker]
        for padrao in faltando:
            with self._escrita:
                enviar_mensagem(sock, {"op": "ASSINAR", "padrao": padrao})

    def _entregar(self, evento: Evento) -> None:
        with self._trava:
            tratadores = [fn for padrao, fns in self._tratadores.items()
                          if casa(padrao, evento.topico) for fn in fns]
        if not tratadores:
            return
        try:
            for tratador in tratadores:
                tratador(evento)
        except Exception as erro:
            print(f"[pubsub:{self.cliente_id}] erro ao tratar {evento.topico} "
                  f"#{evento.id}: {erro!r} (sem ACK; sera reentregue)")
            return
        try:
            self._enviar({"op": "ACK", "id": evento.id})
        except ErroBrokerIndisponivel:
            pass

    def _enviar(self, quadro: Dict[str, Any]) -> None:
        with self._escrita:
            sock = self._sock
            if sock is None or not self.conectado:
                raise ErroBrokerIndisponivel("Sem conexao com o broker.")
            try:
                enviar_mensagem(sock, quadro)
            except OSError as erro:
                raise ErroBrokerIndisponivel(f"Falha ao enviar ao broker: {erro}")

    def _requisitar(self, quadro: Dict[str, Any], timeout: float = 5.0) -> Dict[str, Any]:
        with self._trava:
            self._proxima_req += 1
            req = self._proxima_req
            espera = {"evento": threading.Event(), "resposta": None}
            self._espera[req] = espera
        try:
            self._enviar({**quadro, "req": req})
            if not espera["evento"].wait(timeout):
                raise ErroBrokerIndisponivel("Tempo esgotado esperando o broker.")
        finally:
            with self._trava:
                self._espera.pop(req, None)

        resposta = espera["resposta"]
        if resposta is None:
            raise ErroBrokerIndisponivel("Conexao com o broker perdida.")
        if resposta.get("tipo") == "ERRO":
            raise ErroPubSub(resposta.get("mensagem", "erro desconhecido"))
        return resposta

    def _resolver(self, quadro: Dict[str, Any]) -> None:
        with self._trava:
            espera = self._espera.get(quadro["req"])
        if espera is not None:
            espera["resposta"] = quadro
            espera["evento"].set()

    def _abandonar_requisicoes(self) -> None:
        with self._trava:
            esperas = list(self._espera.values())
        for espera in esperas:
            espera["evento"].set()

class PublicadorComFila:
    def __init__(self, cliente_id: str, host: str = "127.0.0.1", porta: int = 9100,
                 intervalo: float = 0.5) -> None:
        self.cliente = ClientePubSub(cliente_id, host, porta,
                                     reconectar=True, intervalo=intervalo)
        self._fila: Deque[Tuple[str, Dict[str, Any]]] = collections.deque()
        self._cv = threading.Condition()
        self._ativo = False
        self._thread: Optional[threading.Thread] = None

    def iniciar(self) -> "PublicadorComFila":
        self._ativo = True
        self.cliente.iniciar()
        self._thread = threading.Thread(target=self._despachar, daemon=True)
        self._thread.start()
        return self

    def publicar(self, topico: str, corpo: Dict[str, Any]) -> None:
        validar_topico(topico)
        if not isinstance(corpo, dict):
            raise ErroPubSub("O corpo do evento deve ser um dict.")
        with self._cv:
            self._fila.append((topico, corpo))
            self._cv.notify()

    @property
    def pendentes_locais(self) -> int:
        with self._cv:
            return len(self._fila)

    def aguardar_envio(self, timeout: float = 5.0) -> bool:
        limite = time.time() + timeout
        while time.time() < limite:
            if self.pendentes_locais == 0:
                return True
            time.sleep(0.02)
        return self.pendentes_locais == 0

    def fechar(self) -> None:
        with self._cv:
            self._ativo = False
            self._cv.notify_all()
        self.cliente.fechar()

    def _despachar(self) -> None:
        while True:
            with self._cv:
                while self._ativo and not self._fila:
                    self._cv.wait()
                if not self._ativo:
                    return
                topico, corpo = self._fila[0]

            try:
                if not self.cliente.esperar_conexao(0.5):
                    continue
                self.cliente.publicar(topico, corpo)
            except ErroBrokerIndisponivel:
                time.sleep(0.1)
                continue
            except ErroPubSub as erro:
                print(f"[publicador] broker recusou {topico}: {erro}; descartado")

            with self._cv:
                self._fila.popleft()
