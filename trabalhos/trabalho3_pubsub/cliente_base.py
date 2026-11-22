from __future__ import annotations

from comum.core.pojos import NotaInformativa, POJOSerializavel
from comum.pubsub import ClientePubSub, Evento
from trabalho2_rmi.cliente_base import ClienteRMI, formatar
from trabalho3_pubsub.configuracao import (
    HOST_BROKER,
    HOST_SERVIDOR,
    PADRAO_NOTAS,
    PADRAO_VOTACAO,
    PORTA_BROKER,
    PORTA_SERVIDOR,
)

class ClienteComBroker(ClienteRMI):
    def __init__(self, login: str, senha: str,
                 host: str = HOST_SERVIDOR, porta: int = PORTA_SERVIDOR,
                 host_broker: str = HOST_BROKER, porta_broker: int = PORTA_BROKER,
                 ao_receber=None, silencioso: bool = False) -> None:
        super().__init__(login, senha, host, porta)
        self._silencioso = silencioso
        self._host_broker = host_broker
        self._porta_broker = porta_broker
        self._ao_receber = ao_receber
        self._assinante = ClientePubSub(login, host_broker, porta_broker)
        self.recebidas: list = []
        self.eventos_de_voto: list = []

    def _inscrever_no_painel(self) -> None:
        self._assinante.assinar(PADRAO_NOTAS, self._tratar_nota)
        if self.e_admin:
            self._assinante.assinar(PADRAO_VOTACAO, self._tratar_voto)

        self._assinante.iniciar()
        if self._assinante.esperar_conexao(1.5):
            print(f"\nAssinando {PADRAO_NOTAS} no broker "
                  f"{self._host_broker}:{self._porta_broker} (fila duravel '{self._login}').\n")
        else:
            print(f"\nBroker {self._host_broker}:{self._porta_broker} fora do ar. "
                  "A urna continua funcionando; as notas chegam quando ele voltar.\n")

    def _tratar_nota(self, evento: Evento) -> None:
        nota: NotaInformativa = POJOSerializavel.de_dicionario(evento.corpo)
        self.recebidas.append(nota)
        marca = "  (retida enquanto voce estava offline)" if evento.reentrega else ""
        self._mostrar(f"{formatar(nota)}{marca}")
        if self._ao_receber:
            self._ao_receber(nota)

    def _tratar_voto(self, evento: Evento) -> None:
        self.eventos_de_voto.append(evento.corpo)
        self._mostrar(f"[voto] candidato {evento.corpo['numero_candidato']} | "
                      f"total de votos: {evento.corpo['total_de_votos']}")

    def _mostrar(self, texto: str) -> None:
        if not self._silencioso:
            print(f"\n  >>> {texto}\n> ", end="", flush=True)

    @property
    def conectado_ao_broker(self) -> bool:
        return self._assinante.conectado

    def desconectar_do_broker(self) -> None:
        self._assinante.fechar()

    def sair(self) -> None:
        self._assinante.fechar()
        if not self._silencioso:
            print("Cliente encerrado.")
