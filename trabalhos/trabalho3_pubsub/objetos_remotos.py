from __future__ import annotations

import threading
from typing import Any, Dict, List

from comum.core.pojos import Eleitor, NotaInformativa, TIPOS_DE_NOTA, Voto
from comum.core.servicos import ErroDeServico, ServicoVotacao
from comum.pubsub import ErroPubSub, PublicadorComFila
from comum.rmi import ObjetoRemoto, metodo_remoto
from trabalho3_pubsub.configuracao import TOPICO_VOTO, topico_da_nota

class ServicoVotacaoPublicador(ServicoVotacao):
    def __init__(self, duracao_segundos: int, publicador: PublicadorComFila) -> None:
        super().__init__(duracao_segundos=duracao_segundos)
        self._publicador = publicador

    def registrar_voto(self, eleitor: Eleitor, numero_candidato: int) -> Voto:
        voto = super().registrar_voto(eleitor, numero_candidato)
        self._publicador.publicar(TOPICO_VOTO, {
            "numero_candidato": numero_candidato,
            "total_de_votos": len(self._votos),
            "timestamp": voto.timestamp,
        })
        return voto

class PainelPubSub(ObjetoRemoto):
    def __init__(self, publicador: PublicadorComFila) -> None:
        self._publicador = publicador
        self._historico: List[NotaInformativa] = []
        self._trava = threading.Lock()

    @metodo_remoto
    def publicar(self, tipo: str, mensagem: str, autor: str = "SISTEMA") -> int:
        if tipo not in TIPOS_DE_NOTA:
            raise ErroDeServico(f"Tipo invalido. Use um de {TIPOS_DE_NOTA}.")

        nota = NotaInformativa(tipo=tipo, mensagem=f"[{autor}] {mensagem}")
        with self._trava:
            self._historico.append(nota)
            numero = len(self._historico)

        self._publicador.publicar(topico_da_nota(tipo), nota.para_dicionario())
        print(f"[painel] {tipo} ({autor}): {mensagem} -> broker "
              f"({self._publicador.pendentes_locais} na fila local)")
        return numero

    @metodo_remoto
    def historico(self) -> List[NotaInformativa]:
        with self._trava:
            return list(self._historico)

    @metodo_remoto
    def assinantes(self) -> List[Dict[str, Any]]:
        try:
            clientes = self._publicador.cliente.status()
        except ErroPubSub as erro:
            raise ErroDeServico(f"Broker indisponivel: {erro}")
        return [c for c in clientes if c["padroes"]]
