from __future__ import annotations

import queue
import socket
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Set, Tuple

from comum.pubsub.armazenamento import Armazenamento
from comum.pubsub.mensagem import ErroPubSub, casa, validar_padrao, validar_topico
from comum.sockets.enquadramento import enviar_mensagem, receber_mensagem
from comum.sockets.servidor_tcp import ServidorTCP

class _Sessao:
    def __init__(self, cliente: str, conexao: socket.socket) -> None:
        self.cliente = cliente
        self.conexao = conexao
        self.viva = True
        self._saida: "queue.Queue[Optional[dict]]" = queue.Queue()
        threading.Thread(target=self._escrever, daemon=True).start()

    def enviar(self, quadro: Dict[str, Any]) -> None:
        if self.viva:
            self._saida.put(quadro)

    def _escrever(self) -> None:
        while True:
            quadro = self._saida.get()
            if quadro is None:
                break
            try:
                enviar_mensagem(self.conexao, quadro)
            except OSError:
                self.viva = False
                break

    def encerrar(self) -> None:
        self.viva = False
        self._saida.put(None)
        try:
            self.conexao.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

class Broker:
    def __init__(self, porta: int = 0, host: str = "127.0.0.1",
                 caminho_db: str = ":memory:", registrar_log: bool = True) -> None:
        self.host = host
        self._registrar_log = registrar_log
        self.armazenamento = Armazenamento(caminho_db)

        self._padroes: Dict[str, Set[str]] = {
            cliente: set(padroes)
            for cliente, padroes in self.armazenamento.todas_assinaturas().items()
        }
        self._sessoes: Dict[str, _Sessao] = {}
        self._trava = threading.RLock()
        self._parado = False

        self._servidor = ServidorTCP(porta, self._atender, host=host, nome="broker")
        self._servidor.abrir()
        self.porta = self._servidor.porta

    def _log(self, texto: str) -> None:
        if self._registrar_log:
            print(f"[broker] {texto}")

    def iniciar(self) -> None:
        self._log(f"escutando em {self.host}:{self.porta} "
                  f"(banco: {self.armazenamento.caminho})")
        self._servidor.iniciar(anunciar=False)

    def iniciar_em_thread(self) -> threading.Thread:
        return self._servidor.iniciar_em_thread()

    def parar(self) -> None:
        self._parado = True
        self._servidor.parar()
        with self._trava:
            for sessao in list(self._sessoes.values()):
                sessao.encerrar()
            self._sessoes.clear()
        self.armazenamento.fechar()

    def _atender(self, conexao: socket.socket, endereco: Tuple[str, int]) -> None:
        quadro = receber_mensagem(conexao)
        if not quadro or quadro.get("op") != "CONECTAR" or not quadro.get("cliente"):
            enviar_mensagem(conexao, {"tipo": "ERRO",
                                      "mensagem": "Envie CONECTAR primeiro."})
            return

        try:
            sessao = self._conectar(str(quadro["cliente"]), conexao)
        except sqlite3.ProgrammingError:
            return
        try:
            while sessao.viva and not self._parado:
                quadro = receber_mensagem(conexao)
                if quadro is None:
                    break
                self._despachar(sessao, quadro)
        except sqlite3.ProgrammingError:
            if not self._parado:
                raise
        finally:
            self._desconectar(sessao)

    def _conectar(self, cliente: str, conexao: socket.socket) -> _Sessao:
        sessao = _Sessao(cliente, conexao)
        with self._trava:
            antiga = self._sessoes.get(cliente)
            if antiga is not None:
                antiga.encerrar()

            self._sessoes[cliente] = sessao
            pendentes = self.armazenamento.pendentes(cliente)
            sessao.enviar({
                "tipo": "CONECTADO",
                "cliente": cliente,
                "pendentes": len(pendentes),
                "assinaturas": sorted(self._padroes.get(cliente, ())),
            })
            for evento in pendentes:
                sessao.enviar(evento.para_quadro())
        self._log(f"{cliente} conectou ({len(pendentes)} evento(s) retido(s) a entregar)")
        return sessao

    def _desconectar(self, sessao: _Sessao) -> None:
        sessao.encerrar()
        with self._trava:
            if self._sessoes.get(sessao.cliente) is sessao:
                del self._sessoes[sessao.cliente]
                self._log(f"{sessao.cliente} desconectou")

    def _despachar(self, sessao: _Sessao, quadro: Dict[str, Any]) -> None:
        operacao = quadro.get("op")
        req = quadro.get("req")
        try:
            if operacao == "ACK":
                self.armazenamento.confirmar(sessao.cliente, int(quadro["id"]))
                return

            if operacao == "ASSINAR":
                self.assinar(sessao.cliente, validar_padrao(quadro.get("padrao")))
                sessao.enviar({"tipo": "OK", "req": req})

            elif operacao == "CANCELAR":
                self.cancelar(sessao.cliente, str(quadro.get("padrao")))
                sessao.enviar({"tipo": "OK", "req": req})

            elif operacao == "PUBLICAR":
                topico = validar_topico(quadro.get("topico"))
                corpo = quadro.get("corpo", {})
                if not isinstance(corpo, dict):
                    raise ErroPubSub("O corpo do evento deve ser um objeto JSON.")
                evento_id, entregues, retidos = self.publicar(topico, corpo)
                sessao.enviar({"tipo": "PUBLICADO", "req": req, "id": evento_id,
                               "entregues": entregues, "retidos": retidos})

            elif operacao == "STATUS":
                sessao.enviar({"tipo": "STATUS", "req": req, "clientes": self.status()})

            else:
                raise ErroPubSub(f"Operacao desconhecida: {operacao!r}")

        except (ErroPubSub, KeyError, ValueError, TypeError) as erro:
            sessao.enviar({"tipo": "ERRO", "req": req, "mensagem": str(erro)})

    def assinar(self, cliente: str, padrao: str) -> None:
        with self._trava:
            self.armazenamento.adicionar_assinatura(cliente, padrao)
            self._padroes.setdefault(cliente, set()).add(padrao)
        self._log(f"{cliente} assinou {padrao}")

    def cancelar(self, cliente: str, padrao: str) -> None:
        with self._trava:
            self.armazenamento.remover_assinatura(cliente, padrao)
            padroes = self._padroes.get(cliente)
            if padroes is not None:
                padroes.discard(padrao)
                if not padroes:
                    del self._padroes[cliente]
        self._log(f"{cliente} cancelou {padrao}")

    def publicar(self, topico: str, corpo: Dict[str, Any]) -> Tuple[Optional[int], int, int]:
        with self._trava:
            alvos = sorted(cliente for cliente, padroes in self._padroes.items()
                           if any(casa(p, topico) for p in padroes))
            if not alvos:
                self._log(f"{topico}: sem assinantes, descartado")
                return None, 0, 0

            evento = self.armazenamento.reter(topico, corpo, alvos)
            quadro = evento.para_quadro()

            entregues = retidos = 0
            for cliente in alvos:
                sessao = self._sessoes.get(cliente)
                if sessao is not None and sessao.viva:
                    sessao.enviar(quadro)
                    entregues += 1
                else:
                    retidos += 1
        self._log(f"{topico} #{evento.id}: {entregues} entregue(s), {retidos} retido(s)")
        return evento.id, entregues, retidos

    def status(self) -> List[Dict[str, Any]]:
        with self._trava:
            clientes = sorted(set(self._padroes) | set(self._sessoes))
            return [{
                "cliente": cliente,
                "conectado": cliente in self._sessoes and self._sessoes[cliente].viva,
                "padroes": sorted(self._padroes.get(cliente, ())),
                "pendentes": self.armazenamento.contar_pendentes(cliente),
            } for cliente in clientes]
