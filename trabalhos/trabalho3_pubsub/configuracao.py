import os

HOST_SERVIDOR = "127.0.0.1"
PORTA_SERVIDOR = 9003

HOST_BROKER = "127.0.0.1"
PORTA_BROKER = 9100
CAMINHO_BANCO = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "dados", "broker.db")

DURACAO_VOTACAO = 300

PADRAO_NOTAS = "notas.*"
PADRAO_VOTACAO = "votacao.#"
TOPICO_VOTO = "votacao.voto"

def topico_da_nota(tipo: str) -> str:
    return f"notas.{tipo}"
