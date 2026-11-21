import sys
from typing import Tuple

from comum.core.servicos import (
    ServicoAutenticacao,
    administradores_de_exemplo,
    candidatos_de_exemplo,
    eleitores_de_exemplo,
)
from comum.pubsub import PublicadorComFila
from comum.rmi import ServidorRMI
from trabalho2_rmi.objetos_remotos import ServicoAutenticacaoRemoto, ServicoVotacaoRemoto
from trabalho3_pubsub.configuracao import (
    DURACAO_VOTACAO,
    HOST_BROKER,
    HOST_SERVIDOR,
    PORTA_BROKER,
    PORTA_SERVIDOR,
)
from trabalho3_pubsub.objetos_remotos import PainelPubSub, ServicoVotacaoPublicador

def montar(porta: int = PORTA_SERVIDOR, duracao: int = DURACAO_VOTACAO,
           host_broker: str = HOST_BROKER, porta_broker: int = PORTA_BROKER,
           registrar_log: bool = True) -> Tuple[ServidorRMI, PublicadorComFila]:

    publicador = PublicadorComFila("servidor-votacao", host_broker, porta_broker)
    publicador.iniciar()

    servico_votacao = ServicoVotacaoPublicador(duracao, publicador)
    servico_auth = ServicoAutenticacao()

    for candidato in candidatos_de_exemplo():
        servico_votacao.adicionar_candidato(candidato)
    for eleitor in eleitores_de_exemplo():
        servico_auth.cadastrar_eleitor(eleitor)
    for admin in administradores_de_exemplo():
        servico_auth.cadastrar_administrador(admin)

    painel = PainelPubSub(publicador)
    votacao_remota = ServicoVotacaoRemoto(servico_votacao, painel)
    auth_remoto = ServicoAutenticacaoRemoto(servico_auth, votacao_remota)

    servidor = ServidorRMI(porta=porta, host=HOST_SERVIDOR,
                           registrar_log=registrar_log)
    servidor.registrar("auth", auth_remoto)
    servidor.registrar("votacao", votacao_remota)
    servidor.registrar("painel", painel)

    return servidor, publicador

def main() -> None:
    duracao = int(sys.argv[1]) if len(sys.argv) > 1 else DURACAO_VOTACAO
    servidor, publicador = montar(duracao=duracao)

    print(f"[servidor] prazo da votacao: {duracao}s")
    print(f"[servidor] publica no broker {HOST_BROKER}:{PORTA_BROKER}; "
          "nao conhece nenhum assinante")
    print("[servidor] eleitores: kleyton/mariana/joao (senha 123) | admin/admin")
    print("[servidor] objetos publicados: auth, votacao, painel\n")

    try:
        servidor.iniciar()
    finally:
        publicador.fechar()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[servidor] Encerrado pelo usuario.")
