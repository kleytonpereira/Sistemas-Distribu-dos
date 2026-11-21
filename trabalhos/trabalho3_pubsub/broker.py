import os
import sys

from comum.pubsub import Broker
from trabalho3_pubsub.configuracao import CAMINHO_BANCO, HOST_BROKER, PORTA_BROKER

def main() -> None:
    porta = int(sys.argv[1]) if len(sys.argv) > 1 else PORTA_BROKER
    os.makedirs(os.path.dirname(CAMINHO_BANCO), exist_ok=True)

    broker = Broker(porta=porta, host=HOST_BROKER, caminho_db=CAMINHO_BANCO)
    print("[broker] filas duraveis em disco: reiniciar o broker nao perde mensagens.")
    broker.iniciar()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[broker] Encerrado pelo usuario.")
