#!/usr/bin/env bash
# demo_trabalho4.sh — demonstração automática do Trabalho 4 (API REST).
#
# Sobe o servidor (projeto Python/FastAPI) e executa os dois clientes de outras
# linguagens contra ele: o cliente Java (administrador) e o cliente JavaScript
# (eleitor). O segundo enxerga o que o primeiro publicou.
set -u
cd "$(dirname "$0")/trabalho4_ws"

for comando in python3 javac java node; do
    command -v "$comando" > /dev/null || { echo "Falta o comando '$comando'."; exit 2; }
done
python3 -c "import fastapi, uvicorn" 2> /dev/null \
    || { echo "Instale as dependências: pip install -r servidor/requirements.txt"; exit 2; }

PORTA=$(python3 -c "import socket; s = socket.socket(); s.bind(('127.0.0.1', 0)); print(s.getsockname()[1])")
URL="http://127.0.0.1:${PORTA}"
SAIDA=$(mktemp -d)
trap 'kill "${SERVIDOR:-}" 2> /dev/null; rm -rf "$SAIDA"' EXIT

echo "→ compilando o cliente Java"
javac --release 17 -d "$SAIDA/java" cliente_java/src/*.java || exit 1

echo "→ subindo o servidor em $URL"
(cd servidor && exec python3 -m app --porta "$PORTA" > "$SAIDA/servidor.log" 2>&1) &
SERVIDOR=$!
for _ in $(seq 1 50); do
    curl -sf "$URL/saude" > /dev/null 2>&1 && break
    sleep 0.1
done
curl -sf "$URL/saude" > /dev/null || { echo "O servidor não subiu:"; cat "$SAIDA/servidor.log"; exit 1; }

status=0
java -cp "$SAIDA/java" Cliente --demo --url "$URL" || status=1
node cliente_js/cliente.mjs --demo --url "$URL" || status=1

echo
echo "→ requisições recebidas pelo servidor:"
grep -E '"(GET|POST|DELETE) ' "$SAIDA/servidor.log" | sed -E 's/^INFO: +//' \
    | awk '{print $3, $4, $6}' | tr -d '"' \
    | sed -E 's#/sessoes/[0-9a-f]{8}#/sessoes/{id}#; s#\?desde=[0-9]+#?desde=N#' \
    | sort | uniq -c | sort -k1,1nr -k2 | head -14
exit $status
