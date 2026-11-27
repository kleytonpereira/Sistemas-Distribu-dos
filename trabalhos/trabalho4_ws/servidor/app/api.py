from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as ErroHTTP

from app.dominio import Administrador, Eleitor, Pessoa, Sessao
from app.esquemas import (
    ApuracaoSaida,
    CandidatoEntrada,
    CandidatoSaida,
    ErroSaida,
    JaVotouSaida,
    LoginEntrada,
    NotaEntrada,
    NotaSaida,
    PessoaSaida,
    PrazoSaida,
    SessaoCriadaSaida,
    SessaoSaida,
    VotoEntrada,
    VotoSaida,
)
from app.servicos import (
    Aplicacao,
    ErroDeServico,
    NaoAutenticado,
    Proibido,
    aplicacao_de_exemplo,
)

def pessoa_saida(pessoa: Pessoa) -> PessoaSaida:
    if isinstance(pessoa, Eleitor):
        return PessoaSaida(nome=pessoa.nome, login=pessoa.login, tipo="ELEITOR",
                           titulo=pessoa.titulo, ja_votou=pessoa.ja_votou)
    if isinstance(pessoa, Administrador):
        return PessoaSaida(nome=pessoa.nome, login=pessoa.login, tipo="ADMINISTRADOR",
                           matricula=pessoa.matricula)
    return PessoaSaida(nome=pessoa.nome, login=pessoa.login, tipo="PESSOA")

def links_da_sessao(sessao: Sessao) -> dict:
    base = f"/sessoes/{sessao.id}"
    return {
        "self": base,
        "voto": f"{base}/voto",
        "candidatos": "/candidatos",
        "apuracao": "/apuracao",
        "prazo": "/prazo",
        "notas": "/notas",
    }

def criar_api(aplicacao: Optional[Aplicacao] = None) -> FastAPI:
    dominio = aplicacao or aplicacao_de_exemplo()

    api = FastAPI(
        title="API do Sistema de Votacao",
        version="1.0.0",
        description=("Trabalho 4 de Sistemas Distribuidos. Reimplementa o servico "
                     "remoto de votacao como API REST sobre HTTP/JSON."),
    )
    api.state.dominio = dominio

    def sessao_atual(authorization: Optional[str] = Header(default=None)) -> Sessao:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise NaoAutenticado("Envie o cabecalho 'Authorization: Bearer <token>'.")
        return dominio.sessoes.por_token(authorization[7:].strip())

    def exigir_administrador(sessao: Sessao = Depends(sessao_atual)) -> Sessao:
        if not sessao.administrador:
            raise Proibido("Operacao restrita a administradores.")
        return sessao

    def sessao_do_caminho(sessao_id: str, sessao: Sessao = Depends(sessao_atual)) -> Sessao:
        if sessao.id != sessao_id:
            raise Proibido("Esta sessao pertence a outro usuario.")
        return sessao

    @api.exception_handler(ErroDeServico)
    async def tratar_erro_de_servico(_: Request, erro: ErroDeServico):
        cabecalhos = {"WWW-Authenticate": "Bearer"} if erro.codigo_http == 401 else None
        return JSONResponse(status_code=erro.codigo_http, content={"erro": str(erro)},
                            headers=cabecalhos)

    @api.exception_handler(RequestValidationError)
    async def tratar_validacao(_: Request, erro: RequestValidationError):
        detalhes = [f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}"
                    for e in erro.errors()]
        return JSONResponse(status_code=422,
                            content={"erro": "Requisicao invalida: " + "; ".join(detalhes)})

    @api.exception_handler(ErroHTTP)
    async def tratar_erro_http(_: Request, erro: ErroHTTP):
        return JSONResponse(status_code=erro.status_code, content={"erro": str(erro.detail)})

    sessoes = APIRouter(tags=["Sessoes (objeto por referencia)"])
    urna = APIRouter(tags=["Urna (objeto por valor)"])
    painel = APIRouter(tags=["Painel de notas (objeto por valor)"])

    @api.get("/saude", tags=["Servico"])
    def saude():
        return {"status": "ok", "sessoes_abertas": dominio.sessoes.abertas()}

    @sessoes.post("/sessoes", status_code=201, response_model=SessaoCriadaSaida,
                  response_model_exclude_none=True,
                  responses={401: {"model": ErroSaida}})
    def abrir_sessao(dados: LoginEntrada, resposta: Response):
        pessoa = dominio.autenticacao.autenticar(dados.login, dados.senha)
        sessao = dominio.sessoes.abrir(pessoa)
        resposta.headers["Location"] = f"/sessoes/{sessao.id}"
        return SessaoCriadaSaida(id=sessao.id, token=sessao.token,
                                 administrador=sessao.administrador,
                                 pessoa=pessoa_saida(pessoa),
                                 links=links_da_sessao(sessao))

    @sessoes.get("/sessoes/{sessao_id}", response_model=SessaoSaida,
                 response_model_exclude_none=True)
    def ver_sessao(sessao: Sessao = Depends(sessao_do_caminho)):
        return SessaoSaida(id=sessao.id, administrador=sessao.administrador,
                           pessoa=pessoa_saida(sessao.pessoa),
                           links=links_da_sessao(sessao))

    @sessoes.delete("/sessoes/{sessao_id}", status_code=204)
    def encerrar_sessao(sessao: Sessao = Depends(sessao_do_caminho)):
        dominio.sessoes.encerrar(sessao.id)
        return Response(status_code=204)

    @sessoes.post("/sessoes/{sessao_id}/voto", status_code=201, response_model=VotoSaida,
                  responses={409: {"model": ErroSaida}})
    def votar(dados: VotoEntrada, sessao: Sessao = Depends(sessao_do_caminho)):
        if not isinstance(sessao.pessoa, Eleitor):
            raise Proibido("Administradores nao votam.")
        voto = dominio.urna.registrar_voto(sessao.pessoa, dados.numero_candidato)
        return VotoSaida(numero_candidato=voto.candidato.numero,
                         candidato=voto.candidato.nome, timestamp=voto.timestamp)

    @sessoes.get("/sessoes/{sessao_id}/voto", response_model=JaVotouSaida)
    def ja_votei(sessao: Sessao = Depends(sessao_do_caminho)):
        return JaVotouSaida(ja_votou=bool(getattr(sessao.pessoa, "ja_votou", False)))

    @urna.get("/candidatos", response_model=List[CandidatoSaida])
    def listar_candidatos(_: Sessao = Depends(sessao_atual)):
        return [CandidatoSaida.model_validate(c) for c in dominio.urna.candidatos()]

    @urna.get("/candidatos/{numero}", response_model=CandidatoSaida,
              responses={404: {"model": ErroSaida}})
    def ver_candidato(numero: int, _: Sessao = Depends(sessao_atual)):
        return CandidatoSaida.model_validate(dominio.urna.candidato(numero))

    @urna.post("/candidatos", status_code=201, response_model=CandidatoSaida,
               responses={409: {"model": ErroSaida}})
    def adicionar_candidato(dados: CandidatoEntrada, resposta: Response,
                            sessao: Sessao = Depends(exigir_administrador)):
        candidato = dominio.urna.adicionar_candidato(dados.numero, dados.nome, dados.partido)
        dominio.painel.publicar("ATUALIZACAO",
                                f"Novo candidato: {candidato.numero} - {candidato.nome}",
                                sessao.pessoa.nome)
        resposta.headers["Location"] = f"/candidatos/{candidato.numero}"
        return CandidatoSaida.model_validate(candidato)

    @urna.delete("/candidatos/{numero}", response_model=CandidatoSaida,
                 responses={404: {"model": ErroSaida}})
    def remover_candidato(numero: int, sessao: Sessao = Depends(exigir_administrador)):
        candidato = dominio.urna.remover_candidato(numero)
        dominio.painel.publicar("ATUALIZACAO",
                                f"Candidato removido: {candidato.numero} - {candidato.nome}",
                                sessao.pessoa.nome)
        return CandidatoSaida.model_validate(candidato)

    @urna.get("/apuracao", response_model=ApuracaoSaida)
    def apurar(_: Sessao = Depends(sessao_atual)):
        return dominio.urna.apurar()

    @urna.get("/prazo", response_model=PrazoSaida)
    def prazo(_: Sessao = Depends(sessao_atual)):
        return PrazoSaida(segundos_restantes=dominio.urna.segundos_restantes(),
                          encerrada=dominio.urna.encerrada())

    @painel.get("/notas", response_model=List[NotaSaida])
    def listar_notas(desde: int = Query(default=0, ge=0),
                     _: Sessao = Depends(sessao_atual)):
        return [NotaSaida.model_validate(n) for n in dominio.painel.listar(desde)]

    @painel.post("/notas", status_code=201, response_model=NotaSaida,
                 responses={422: {"model": ErroSaida}})
    def publicar_nota(dados: NotaEntrada, sessao: Sessao = Depends(exigir_administrador)):
        nota = dominio.painel.publicar(dados.tipo, dados.mensagem, sessao.pessoa.nome)
        return NotaSaida.model_validate(nota)

    api.include_router(sessoes)
    api.include_router(urna)
    api.include_router(painel)
    return api
