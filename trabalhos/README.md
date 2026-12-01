# QXD0043 — Sistemas Distribuídos · Trabalhos

UFC Quixadá · Prof. Antonio Rafael Braga
**Serviço remoto usado nos quatro trabalhos:** sistema de votação
**Linguagem:** Python 3.10+ (só biblioteca padrão, exceto o servidor do T4)

Todos os comandos rodam **da raiz desta árvore** (esta pasta), com `python3 -m`.

```bash
python3 -m trabalho1_votacao.questao3_serializacao.servidor
```

## Estrutura

```
comum/                      compartilhado por todos os trabalhos
├── core/                     entidades e regras de negócio (não conhece rede)
├── sockets/                  TCP e multicast (não conhece votação)
├── rmi/                      invocação de método remoto (não conhece votação)
└── pubsub/                   broker publish-subscribe (não conhece votação)

trabalho1_votacao/          T1 — comunicação entre processos (sockets)
trabalho2_rmi/              T2 — RPC / RMI (sem sockets)
trabalho3_pubsub/           T3 — comunicação indireta (publish-subscribe)
trabalho4_ws/               T4 — Web Service / API REST (3 projetos independentes)
├── servidor/                 Python + FastAPI
├── cliente_java/             Java, só JDK
└── cliente_js/               Node, sem dependências
```

## Trabalho 1 — Comunicação entre processos

Comandos em [`trabalho1_votacao/README.md`](trabalho1_votacao/README.md).

```bash
./demo_trabalho1.sh
```

## Trabalho 2 — RPC / RMI

Comandos em [`trabalho2_rmi/README.md`](trabalho2_rmi/README.md).

```bash
./demo_trabalho2.sh
```

## Trabalho 3 — Comunicação indireta

Comandos, tópicos e relatório técnico em [`trabalho3_pubsub/README.md`](trabalho3_pubsub/README.md).

```bash
./demo_trabalho3.sh
```

## Trabalho 4 — Web Service / API REST

Comandos, operações da API e relatório em [`trabalho4_ws/README.md`](trabalho4_ws/README.md).
Precisa de `pip install -r trabalho4_ws/servidor/requirements.txt`, JDK 17+ e Node 18+.

```bash
./demo_trabalho4.sh
```

## Testes

```bash
python3 -m unittest discover -s trabalho1_votacao/testes -t .
python3 -m unittest discover -s trabalho2_rmi/testes -t .
python3 -m unittest discover -s trabalho3_pubsub/testes -t .
(cd trabalho4_ws/servidor && python3 -m unittest discover -s testes -t .)
```

## Usuários de exemplo

Eleitores `kleyton`, `mariana`, `joao` (senha `123`) · administrador `admin` (senha `admin`).
