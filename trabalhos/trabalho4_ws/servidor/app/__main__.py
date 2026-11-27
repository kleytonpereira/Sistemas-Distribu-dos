import argparse

import uvicorn

from app.api import criar_api
from app.servicos import aplicacao_de_exemplo

def main() -> None:
    parser = argparse.ArgumentParser(description="Servidor da API de votacao (Trabalho 4).")
    parser.add_argument("--host", default="127.0.0.1",
                        help="use 0.0.0.0 para aceitar clientes de outra maquina")
    parser.add_argument("--porta", type=int, default=8400)
    parser.add_argument("--duracao", type=int, default=300,
                        help="prazo da votacao em segundos")
    args = parser.parse_args()

    print(f"[servidor] API em http://{args.host}:{args.porta}  (documentacao: /docs)")
    print(f"[servidor] prazo da votacao: {args.duracao}s")
    print("[servidor] eleitores: kleyton/mariana/joao (senha 123) | admin/admin\n")

    uvicorn.run(criar_api(aplicacao_de_exemplo(args.duracao)),
                host=args.host, port=args.porta, log_level="info")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[servidor] Encerrado pelo usuario.")
