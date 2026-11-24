# Trabalho 3 — Comunicação Indireta (Publish-Subscribe)

Evolução do sistema de votação do Trabalho 2: o `PainelDeNotas`, que chamava cada
cliente de volta por RMI, foi substituído por um **broker publish-subscribe**
baseado em tópicos, com filas duráveis por assinante (opção B do enunciado).

Login, votação e apuração continuam por RMI (comunicação direta, pedido-resposta).
O que mudou foi a **disseminação de eventos**: notas do administrador e votos
registrados agora passam pelo broker.

## Como executar

```bash
python3 -m trabalho3_pubsub.broker                      # terminal 1
python3 -m trabalho3_pubsub.servidor                    # terminal 2
python3 -m trabalho3_pubsub.cliente_eleitor kleyton 123 # terminal 3
python3 -m trabalho3_pubsub.cliente_eleitor mariana 123 # terminal 4
python3 -m trabalho3_pubsub.cliente_admin admin admin   # terminal 5
```

Para ver o desacoplamento temporal: feche o cliente da `mariana` (opção 0), publique
notas pelo admin (opção 3), confira a fila dela no admin (opção 6) e entre de novo
com `mariana`. As notas retidas aparecem ao conectar.

Para ver a falha do broker: derrube o terminal 1 com `Ctrl+C`, publique uma nota
pelo admin (o servidor aceita e guarda na fila local) e suba o broker de novo.

## Demonstração automática

```bash
./demo_trabalho3.sh
```

Percorre num processo só: desacoplamento espacial, voto como evento anônimo,
cliente offline recebendo ao voltar e queda e volta do broker.

## Testes e benchmark

```bash
python3 -m unittest discover -s trabalho3_pubsub/testes -t .
python3 -m trabalho3_pubsub.benchmark
```

## O que mudou em relação ao Trabalho 2

| | Trabalho 2 (callback RMI) | Trabalho 3 (pub-sub) |
|---|---|---|
| quem conhece os receptores | o servidor guarda uma referência por cliente | ninguém além do broker |
| cliente precisa hospedar um servidor | sim (`ServidorRMI` só para receber) | não, só abre uma conexão de saída |
| receptor offline | a chamada falha e o cliente é removido da lista | a nota fica retida e chega ao voltar |
| ordem de entrega | uma thread por callback, sem ordem garantida | FIFO por assinante |
| filtragem | todos recebem tudo | por tópico (`notas.*`, `votacao.#`) |

## Tópicos

| Tópico | Publicado quando | Assinam |
|--------|------------------|---------|
| `notas.NOTIFICACAO` / `notas.ALERTA` / `notas.ATUALIZACAO` | admin publica nota; candidato adicionado ou removido | todos (`notas.*`) |
| `votacao.voto` | um voto é registrado (só número do candidato e total, sem identificar o eleitor) | administrador (`votacao.#`) |

`*` casa um nível e `#` casa o resto (`votacao.#` casa `votacao.voto`).

## Onde cada exigência foi atendida

| Exigência | Onde |
|-----------|------|
| uma abordagem de comunicação indireta (opção B) | `comum/pubsub/broker.py` |
| intermediário (broker / event bus) | `Broker`, processo próprio (`python3 -m trabalho3_pubsub.broker`) |
| integração funcional com o projeto | `PainelPubSub` e `ServicoVotacaoPublicador` em `trabalho3_pubsub/objetos_remotos.py` |
| desacoplamento espacial | o servidor só tem o endereço do broker (`PublicadorComFila`); o cliente só tem o do broker para receber. Teste: `teste_servidor_nao_guarda_nenhum_receptor` |
| desacoplamento temporal | filas duráveis por assinante em SQLite (`comum/pubsub/armazenamento.py`). Teste: `teste_assinante_offline_recebe_ao_voltar_na_ordem` |
| robustez: receptor cai | evento retido até o ACK do assinante |
| robustez: broker cai | banco em disco preserva assinaturas e filas; clientes reconectam sozinhos; servidor guarda eventos numa fila local. Testes: `TesteFalhaDoBroker` e `teste_servidor_continua_publicando_com_o_broker_fora_do_ar` |
| relatório técnico | seção abaixo |

## Garantias de entrega

- **Entrega ao menos uma vez.** O broker só apaga o evento da fila quando o assinante
  envia `ACK`, depois de o tratador ter rodado. Se o cliente cair no meio, o evento
  volta na reconexão (marcado como `reentrega`).
- **Ordem FIFO por assinante.** Os eventos são numerados, enfileirados e reenviados
  em ordem de id. Não há ordem global entre assinantes diferentes.
- **Assinatura durável.** Identificada pelo `cliente_id` (o login). O mesmo login em
  outra conexão derruba a anterior.
- **Evento sem assinante é descartado.** Não há retenção para quem ainda não assinou.

## Protocolo do broker

Quadros JSON com prefixo de tamanho (os mesmos de `comum/sockets/enquadramento.py`).

| Cliente → broker | Resposta |
|------------------|----------|
| `CONECTAR {cliente}` | `CONECTADO {pendentes, assinaturas}` e depois as entregas retidas |
| `ASSINAR {padrao}` / `CANCELAR {padrao}` | `OK` |
| `PUBLICAR {topico, corpo}` | `PUBLICADO {id, entregues, retidos}` |
| `ACK {id}` | (nenhuma) |
| `STATUS` | `STATUS {clientes: [...]}` |

O broker empurra `ENTREGA {id, topico, corpo, timestamp, reentrega}`.

## Estrutura

```
comum/pubsub/                  infraestrutura (não conhece votação)
├── mensagem.py                  Evento, validação e casamento de tópicos
├── armazenamento.py             SQLite: assinaturas, eventos e filas pendentes
├── broker.py                    o intermediário
└── cliente.py                   ClientePubSub e PublicadorComFila

trabalho3_pubsub/
├── configuracao.py
├── broker.py                    ponto de entrada do broker
├── servidor.py                  servidor RMI do T2 + publicador
├── objetos_remotos.py           PainelPubSub e ServicoVotacaoPublicador
├── cliente_base.py              reaproveita o ClienteRMI do T2
├── cliente_eleitor.py
├── cliente_admin.py
├── demonstracao.py
├── benchmark.py
└── testes/teste_tudo.py
```

---

# Relatório Técnico

## 1. Justificativa da escolha

No Trabalho 2 o `PainelDeNotas` acoplava servidor e clientes de duas formas. No
espaço, ele guardava a referência remota de cada cliente e chamava `receber_nota`
em cada uma, o que obrigava todo cliente a hospedar um servidor RMI só para receber
avisos. No tempo, quem estava offline fazia a chamada falhar e era removido da lista,
então perdia a nota.

O problema do projeto é disseminar eventos (notas do administrador, mudanças de
candidatos, votos registrados) para um número variável de interessados, que entram e
saem durante a votação. Escolhemos **publish-subscribe** porque ele encaixa nesse
padrão:

- o **tópico** separa os tipos de evento. Eleitores assinam `notas.*`; o administrador
  assina também `votacao.#` e acompanha os votos sem que os eleitores recebam isso;
- o servidor passa a publicar sem saber quantos assinantes existem nem onde estão;
- a **assinatura durável** dá a cada cliente uma fila própria, o que resolve o
  desacoplamento temporal.

Descartamos as outras opções. A **comunicação em grupo** (multicast do Trabalho 1)
não retém nada para quem está fora do grupo. A **fila de mensagens** pura entrega cada
mensagem a um único consumidor, e aqui cada nota precisa chegar a todos os eleitores,
o que na prática exigiria uma fila por eleitor, que é exatamente a assinatura durável
do pub-sub. O **espaço de tuplas** serve para memória compartilhada associativa, não
para notificação de eventos.

## 2. Análise: flexibilidade, overhead e complexidade

**O que ganhamos.** O servidor não guarda mais nenhum receptor (`registrar_receptor`
e `inscritos` deixaram de existir). Clientes entram, saem e reentram sem que o servidor
note. Se o broker cair, o servidor continua aceitando chamadas RMI e guarda os eventos
numa fila local até ele voltar, e os clientes reconectam sozinhos.

**O que custou.** O intermediário adiciona um salto (publicador → broker → assinante),
a recodificação do evento, o ACK e, no caso durável, uma escrita em disco. Medimos com
`benchmark.py` (localhost, uma máquina, 5 rodadas por linha, mediana com a faixa entre
rodadas; latência de uma mensagem entregue a todos os assinantes):

| Cenário | Assin. | Latência mediana (ms) | p95 (ms) | msg/s |
|---------|:------:|:---------------------:|:--------:|:-----:|
| direto, TCP ponto a ponto | 1 | 0,04 (0,01–0,07) | 0,05 (0,02–0,29) | 62073 |
| broker em memória | 1 | 0,42 (0,35–0,50) | 0,93 (0,76–1,17) | 2744 |
| broker com SQLite em disco | 1 | 0,35 (0,30–0,49) | 0,60 (0,46–0,72) | 2810 |
| direto, TCP ponto a ponto | 5 | 0,19 (0,09–0,25) | 0,28 (0,24–0,38) | 4881 |
| broker em memória | 5 | 1,27 (0,61–1,73) | 1,87 (0,79–2,12) | 721 |
| broker com SQLite em disco | 5 | 1,67 (1,00–1,94) | 2,56 (1,51–2,80) | 556 |

Leitura dos números:

- O broker multiplica a latência por cerca de 7 a 10 vezes em relação ao envio direto,
  mas em termos absolutos a mediana fica abaixo de 2 ms (o p95 chega a 2,6 ms com 5
  assinantes). Para notas digitadas por um administrador e um evento por voto, isso é
  irrelevante para o usuário.
- A vazão cai de dezenas de milhares para alguns milhares de mensagens por segundo. Uma
  parte vem de o `publicar` esperar a confirmação do broker (`PUBLICADO`), que o envio
  direto não tem, então a comparação favorece o direto.
- A persistência em SQLite ficou **dentro do ruído** com 1 assinante (as faixas se
  sobrepõem) e custou um pouco mais com 5. O custo dominante é o salto extra e o
  fan-out. O broker serializa e envia uma cópia por assinante.
- Os números oscilaram bastante entre rodadas (por isso a faixa). Em execuções de uma
  rodada só, o broker em memória chegou a aparecer mais lento que o em disco, o que
  contraria o esperado e indica variação de medição (provavelmente do escalonamento das
  threads do Python), não um efeito real da persistência.

**Complexidade de gerenciamento.** Passou a existir um processo a mais para operar e
monitorar; o broker é ponto único de falha; há estado persistente (o banco) a manter;
a entrega "ao menos uma vez" exige que o tratador tolere duplicatas; e filas de
assinantes que nunca voltam crescem sem limite.

## 3. Como mitigar

Já implementado:

- fila local no publicador (`PublicadorComFila`): o servidor não bloqueia nem perde
  eventos quando o broker cai;
- banco em modo WAL e reconexão automática dos clientes;
- publicação do voto sem identificar o eleitor, para a fila não virar um registro de
  quem votou.

Não implementado (limitações conhecidas):

- **Vazão:** publicar em lote, ou sem esperar a confirmação de cada mensagem, e
  serializar o evento uma vez só para todos os assinantes.
- **Filas sem limite:** aplicar TTL ou tamanho máximo por assinante.
- **Ponto único de falha:** replicar o broker; em produção, usar RabbitMQ ou Kafka.
- **Fila local em memória:** se o servidor cair antes de o broker voltar, os eventos
  ainda não enviados se perdem. Persistir essa fila resolveria.
- **Durabilidade:** com `synchronous=NORMAL`, uma queda do sistema operacional pode
  perder as últimas transações. A troca por `FULL` custa latência.
