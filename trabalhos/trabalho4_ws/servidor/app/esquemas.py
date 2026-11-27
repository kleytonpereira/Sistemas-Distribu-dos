from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

class LoginEntrada(BaseModel):
    login: str
    senha: str

class PessoaSaida(BaseModel):
    nome: str
    login: str
    tipo: str
    titulo: Optional[str] = None
    ja_votou: Optional[bool] = None
    matricula: Optional[str] = None

class SessaoSaida(BaseModel):
    id: str
    administrador: bool
    pessoa: PessoaSaida
    links: Dict[str, str]

class SessaoCriadaSaida(SessaoSaida):
    token: str

class CandidatoEntrada(BaseModel):
    numero: int
    nome: str = Field(min_length=1)
    partido: str = "SEM PARTIDO"

class CandidatoSaida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    numero: int
    nome: str
    partido: str
    votos: int

class VotoEntrada(BaseModel):
    numero_candidato: int

class VotoSaida(BaseModel):
    numero_candidato: int
    candidato: str
    timestamp: int

class JaVotouSaida(BaseModel):
    ja_votou: bool

class NotaEntrada(BaseModel):
    tipo: str
    mensagem: str

class NotaSaida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tipo: str
    mensagem: str
    timestamp: int

class LinhaDeApuracao(BaseModel):
    numero: int
    nome: str
    partido: str
    votos: int
    percentual: float

class ApuracaoSaida(BaseModel):
    total_de_votos: int
    encerrada: bool
    resultado: List[LinhaDeApuracao]
    vencedor: Optional[LinhaDeApuracao] = None

class PrazoSaida(BaseModel):
    segundos_restantes: int
    encerrada: bool

class ErroSaida(BaseModel):
    erro: str
