# Trabalho 4 — Web Service / API REST

Reimplementação do serviço de votação do Trabalho 2 como **API REST sobre HTTP/JSON**.
Nenhuma linha do projeto cria sockets ou usa RMI: o servidor roda sobre
FastAPI/uvicorn e os clientes usam as bibliotecas HTTP das próprias linguagens.

São **três projetos independentes**:

```
trabalho4_ws/
├── servidor/          Python 3 + FastAPI   (o serviço)
├── cliente_java/      Java 17+, só JDK     (cliente 1)
└── cliente_js/        Node 18+, sem libs   (cliente 2)
```

O servidor não importa código dos clientes nem do `comum/` dos trabalhos anteriores. O
modelo de domínio foi reescrito dentro de `servidor/app/`.

## Como executar

Servidor (a documentação interativa da API fica em `/docs`):

```bash
cd trabalho4_ws/servidor
pip install -r requirements.txt
python3 -m app                       # http://127.0.0.1:8400
```

Cliente JavaScript:

```bash
cd trabalho4_ws/cliente_js
node cliente.mjs kleyton 123         # eleitor
node cliente.mjs admin admin         # administrador
```

Cliente Java:

```bash
cd trabalho4_ws/cliente_java
javac -d out src/*.java
java -cp out Cliente kleyton 123     # eleitor
java -cp out Cliente admin admin     # administrador
```

Os dois clientes mostram o menu do perfil que fez login e têm o modo `--demo`, que
roda um roteiro com verificações e termina com código de saída diferente de zero se
algo falhar. Usuários de exemplo: eleitores `kleyton`, `mariana`, `joao` (senha `123`);
administrador `admin` (senha `admin`).

### Demonstração automática

```bash
./demo_trabalho4.sh
```

Sobe o servidor numa porta livre, roda o cliente Java (administrador) e em seguida o
cliente JavaScript (eleitor), que enxerga as notas publicadas pelo primeiro.

### Servidor e clientes em máquinas diferentes

Quem hospeda o servidor libera conexões externas, e os clientes apontam para o IP dele
(a porta 8400 precisa estar liberada no firewall):

```bash
python3 -m app --host 0.0.0.0 --porta 8400 --duracao 600
node cliente.mjs kleyton 123 --url http://192.168.0.10:8400
java -cp out Cliente admin admin --url http://192.168.0.10:8400
```

Também vale a variável de ambiente `API_URL`. Servidor e clientes são processos
independentes, então podem rodar na mesma máquina ou em máquinas diferentes.

### Testes

```bash
cd trabalho4_ws/servidor && python3 -m unittest discover -s testes -t .
cd trabalho4_ws/cliente_java && javac -d out src/*.java teste/JsonTeste.java && java -cp out JsonTeste
```

## Onde cada exigência foi atendida

| Exigência | Onde |
|-----------|------|
| WS/API, sem sockets nem RMI | `servidor/app/api.py` (FastAPI, HTTP + JSON) |
| ≥3 objetos distribuídos no servidor | `Sessao` (via `RegistroDeSessoes`), `ServicoVotacao` (a urna) e `PainelDeNotas`, mais `ServicoAutenticacao`; cada um exposto como recurso com URI |
| servidor em projeto separado do cliente | pasta `servidor/`, sem dependência dos clientes |
| cliente em ≥2 linguagens diferentes da do serviço | `cliente_java/` (Java) e `cliente_js/` (JavaScript); o serviço é Python |
| ≥4 classes entidade | `servidor/app/dominio.py`: `Pessoa`, `Eleitor`, `Administrador`, `Candidato`, `Voto`, `NotaInformativa`, `Sessao` |
| ≥2 agregações ("tem-um") | `Voto` tem-um `Eleitor` e tem-um `Candidato`; `Sessao` tem-uma `Pessoa` |
| ≥2 extensões ("é-um") | `Eleitor` é-uma `Pessoa`; `Administrador` é-uma `Pessoa` |
| ≥4 métodos para invocação remota | 13 operações HTTP (tabela abaixo) |
| passagem por referência | `Sessao`: o login devolve uma URI e as operações rodam no objeto do servidor |
| passagem por valor | candidatos, apuração, notas e voto viajam como cópias JSON |
| representação externa de dados | JSON (`servidor/app/esquemas.py`) |

## Operações da API

Autenticação: `Authorization: Bearer <token>`, devolvido no login. "Admin" exige sessão
de administrador. Erros vêm como `{"erro": "mensagem"}`.

| Operação | Quem | Sucesso | Erros |
|----------|------|---------|-------|
| `POST /sessoes` | público | 201 + `Location` | 401 login ou senha inválidos |
| `GET /sessoes/{id}` | dono da sessão | 200 | 401, 403 |
| `DELETE /sessoes/{id}` | dono da sessão | 204 | 401, 403 |
| `POST /sessoes/{id}/voto` | dono, eleitor | 201 | 403 (admin), 404 (candidato), 409 (já votou ou prazo encerrado) |
| `GET /sessoes/{id}/voto` | dono da sessão | 200 `{ja_votou}` | 401, 403 |
| `GET /candidatos` | qualquer sessão | 200 | 401 |
| `GET /candidatos/{numero}` | qualquer sessão | 200 | 404 |
| `POST /candidatos` | admin | 201 + `Location` | 403, 409 (número repetido), 422 |
| `DELETE /candidatos/{numero}` | admin | 200 (o removido) | 403, 404 |
| `GET /apuracao` | qualquer sessão | 200 | 401 |
| `GET /prazo` | qualquer sessão | 200 | 401 |
| `GET /notas?desde=N` | qualquer sessão | 200 (notas com id > N) | 401 |
| `POST /notas` | admin | 201 | 403, 422 (tipo inválido) |

Há ainda `GET /saude`, sem autenticação, que informa se o servidor está de pé.

## Do RMI do Trabalho 2 para o REST

| Trabalho 2 (RMI) | Trabalho 4 (REST) |
|------------------|-------------------|
| `auth.login(login, senha)` | `POST /sessoes` |
| `sessao.quem_sou()` | `GET /sessoes/{id}` |
| `sessao.votar(n)` | `POST /sessoes/{id}/voto` |
| `sessao.ja_votei()` | `GET /sessoes/{id}/voto` |
| `urna.listar_candidatos()` | `GET /candidatos` |
| `urna.segundos_restantes()` | `GET /prazo` |
| `urna.apurar()` | `GET /apuracao` |
| `urna.adicionar_candidato(...)` | `POST /candidatos` |
| `urna.remover_candidato(n)` | `DELETE /candidatos/{n}` |
| `painel.publicar(...)` | `POST /notas` |
| `painel.historico()` | `GET /notas` |
| `painel.registrar_receptor` + callback `receber_nota` | `GET /notas?desde=N` (consulta periódica) |

## Referência × valor

**Por referência.** O login cria uma `Sessao` no servidor e devolve seu identificador e
os links (`/sessoes/{id}`, `/sessoes/{id}/voto`, ...). O cliente guarda só a URI e
invoca operações nela, e o objeto, com o eleitor preso a ele e o estado `ja_votou`,
continua no servidor. O teste
`teste_a_operacao_executa_no_servidor_sobre_o_objeto_da_sessao` mostra que uma segunda
sessão do mesmo eleitor enxerga o voto feito pela primeira.

**Por valor.** Candidatos, apuração, notas e voto chegam como JSON, isto é, cópias.
Alterar a cópia no cliente não muda o servidor. Isso é verificado pelo teste
`teste_alterar_a_copia_nao_altera_o_servidor` e pela demonstração do cliente JavaScript,
que altera `votos` para 9999 localmente e confere que o servidor continua com 0.

## Decisões de projeto

- **REST/JSON em vez de SOAP.** O formato é legível e o FastAPI gera a documentação
  OpenAPI em `/docs` a partir dos mesmos esquemas usados na validação.
- **Notas por consulta periódica, não por callback.** Em HTTP puro o servidor não
  inicia conexão com o cliente, e sem sockets não há como empurrar. Cada nota tem um id
  crescente e `?desde=N` devolve só as novas. Os clientes consultam a cada 2 s, então o
  aviso pode chegar com esse atraso. A entrega por push ficou no Trabalho 3.
- **Voto anônimo.** A resposta de `POST .../voto` traz o candidato e o instante, nunca o
  eleitor. Internamente `Voto` guarda o `Eleitor` para impedir voto duplo.
- **Senha nunca sai do servidor.** Nenhum esquema de resposta inclui o campo. A
  comparação usa `secrets.compare_digest`.
- **Domínio duplicado.** O servidor tem a própria cópia das entidades para ser um projeto
  independente, ao custo de manter dois modelos parecidos (T2 e T4).
- **Concorrência.** O registro do voto roda sob trava; o teste
  `teste_dois_votos_simultaneos_do_mesmo_eleitor_contam_uma_vez` dispara 20 threads
  para o mesmo eleitor e exige exatamente um voto.

## Limitações

- O estado fica em memória, e reiniciar o servidor volta ao cadastro de exemplo.
- As senhas do cadastro de exemplo estão em texto, como no Trabalho 2, e o tráfego é
  HTTP simples, sem TLS.
- O token só deixa de valer no `DELETE /sessoes/{id}`; não expira por tempo.
- Não há paginação em `/notas`.
