#!/usr/bin/env bash
# demo_trabalho3.sh — demonstração automática do Trabalho 3 (Publish-Subscribe).
#
# Mostra, em sequência: desacoplamento espacial, voto como evento anônimo,
# desacoplamento temporal (cliente offline), e queda/volta do broker.
set -u
cd "$(dirname "$0")"
python3 -m trabalho3_pubsub.demonstracao
