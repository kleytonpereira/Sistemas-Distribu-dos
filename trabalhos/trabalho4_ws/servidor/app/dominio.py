from __future__ import annotations

import time
from dataclasses import dataclass, field

TIPOS_DE_NOTA = ("NOTIFICACAO", "ALERTA", "ATUALIZACAO")

def agora() -> int:
    return int(time.time())

@dataclass
class Pessoa:
    nome: str
    login: str
    senha: str

@dataclass
class Eleitor(Pessoa):
    titulo: str = ""
    ja_votou: bool = False

@dataclass
class Administrador(Pessoa):
    matricula: str = ""

@dataclass
class Candidato:
    numero: int
    nome: str
    partido: str = "SEM PARTIDO"
    votos: int = 0

@dataclass
class Voto:
    eleitor: Eleitor
    candidato: Candidato
    timestamp: int = field(default_factory=agora)

@dataclass
class NotaInformativa:
    id: int
    tipo: str
    mensagem: str
    timestamp: int = field(default_factory=agora)

@dataclass
class Sessao:
    id: str
    token: str
    pessoa: Pessoa
    criada_em: int = field(default_factory=agora)

    @property
    def administrador(self) -> bool:
        return isinstance(self.pessoa, Administrador)
