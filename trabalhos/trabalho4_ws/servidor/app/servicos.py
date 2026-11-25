from __future__ import annotations

import secrets
import threading
import time
from typing import Dict, List, Optional

from app.dominio import (
    TIPOS_DE_NOTA,
    Administrador,
    Candidato,
    Eleitor,
    NotaInformativa,
    Pessoa,
    Sessao,
    Voto,
)

class ErroDeServico(Exception):
    codigo_http = 400

class NaoAutenticado(ErroDeServico):
    codigo_http = 401

class Proibido(ErroDeServico):
    codigo_http = 403

class NaoEncontrado(ErroDeServico):
    codigo_http = 404

class Conflito(ErroDeServico):
    codigo_http = 409

class DadoInvalido(ErroDeServico):
    codigo_http = 422

class ServicoAutenticacao:
    def __init__(self) -> None:
        self._trava = threading.RLock()
        self._pessoas: Dict[str, Pessoa] = {}

    def cadastrar(self, pessoa: Pessoa) -> Pessoa:
        with self._trava:
            if pessoa.login in self._pessoas:
                raise Conflito(f"Login '{pessoa.login}' ja cadastrado.")
            self._pessoas[pessoa.login] = pessoa
            return pessoa

    def autenticar(self, login: str, senha: str) -> Pessoa:
        with self._trava:
            pessoa = self._pessoas.get(login)
        senha_certa = pessoa.senha if pessoa is not None else ""
        confere = secrets.compare_digest(senha.encode(), senha_certa.encode())
        if pessoa is None or not confere:
            raise NaoAutenticado("Login ou senha invalidos.")
        return pessoa

class RegistroDeSessoes:
    def __init__(self) -> None:
        self._trava = threading.RLock()
        self._por_id: Dict[str, Sessao] = {}
        self._por_token: Dict[str, Sessao] = {}

    def abrir(self, pessoa: Pessoa) -> Sessao:
        sessao = Sessao(id=secrets.token_hex(4), token=secrets.token_urlsafe(24),
                        pessoa=pessoa)
        with self._trava:
            self._por_id[sessao.id] = sessao
            self._por_token[sessao.token] = sessao
        return sessao

    def por_token(self, token: Optional[str]) -> Sessao:
        with self._trava:
            sessao = self._por_token.get(token or "")
        if sessao is None:
            raise NaoAutenticado("Sessao ausente ou expirada. Faca login em POST /sessoes.")
        return sessao

    def encerrar(self, sessao_id: str) -> None:
        with self._trava:
            sessao = self._por_id.pop(sessao_id, None)
            if sessao is not None:
                self._por_token.pop(sessao.token, None)

    def abertas(self) -> int:
        with self._trava:
            return len(self._por_id)

class ServicoVotacao:
    def __init__(self, duracao_segundos: int = 300) -> None:
        self._trava = threading.RLock()
        self._candidatos: Dict[int, Candidato] = {}
        self._votos: List[Voto] = []
        self._inicio = time.time()
        self._duracao = duracao_segundos

    def segundos_restantes(self) -> int:
        restante = self._duracao - (time.time() - self._inicio)
        return max(0, int(restante))

    def encerrada(self) -> bool:
        return self.segundos_restantes() <= 0

    def adicionar_candidato(self, numero: int, nome: str, partido: str) -> Candidato:
        if numero < 0:
            raise DadoInvalido("O numero do candidato nao pode ser negativo.")
        if not nome.strip():
            raise DadoInvalido("O nome do candidato e' obrigatorio.")
        with self._trava:
            if numero in self._candidatos:
                raise Conflito(f"Ja existe candidato com numero {numero}.")
            candidato = Candidato(numero=numero, nome=nome.strip(),
                                  partido=partido.strip() or "SEM PARTIDO")
            self._candidatos[numero] = candidato
            return candidato

    def remover_candidato(self, numero: int) -> Candidato:
        with self._trava:
            candidato = self._candidatos.pop(numero, None)
        if candidato is None:
            raise NaoEncontrado(f"Candidato {numero} nao encontrado.")
        return candidato

    def candidato(self, numero: int) -> Candidato:
        with self._trava:
            candidato = self._candidatos.get(numero)
        if candidato is None:
            raise NaoEncontrado(f"Candidato {numero} nao encontrado.")
        return candidato

    def candidatos(self) -> List[Candidato]:
        with self._trava:
            return sorted(self._candidatos.values(), key=lambda c: c.numero)

    def registrar_voto(self, eleitor: Eleitor, numero_candidato: int) -> Voto:
        with self._trava:
            if self.encerrada():
                raise Conflito("Prazo encerrado: a urna nao aceita mais votos.")
            candidato = self._candidatos.get(numero_candidato)
            if candidato is None:
                raise NaoEncontrado(f"Candidato {numero_candidato} nao existe.")
            if eleitor.ja_votou:
                raise Conflito("Este eleitor ja votou.")

            voto = Voto(eleitor=eleitor, candidato=candidato)
            self._votos.append(voto)
            candidato.votos += 1
            eleitor.ja_votou = True
            return voto

    def apurar(self) -> dict:
        with self._trava:
            total = len(self._votos)
            linhas = []
            for candidato in self.candidatos():
                percentual = (candidato.votos / total * 100) if total else 0.0
                linhas.append({
                    "numero": candidato.numero,
                    "nome": candidato.nome,
                    "partido": candidato.partido,
                    "votos": candidato.votos,
                    "percentual": round(percentual, 2),
                })
            vencedor = max(linhas, key=lambda r: r["votos"], default=None)
            if vencedor is not None and vencedor["votos"] == 0:
                vencedor = None
            return {
                "total_de_votos": total,
                "encerrada": self.encerrada(),
                "resultado": linhas,
                "vencedor": vencedor,
            }

class PainelDeNotas:
    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._notas: List[NotaInformativa] = []

    def publicar(self, tipo: str, mensagem: str, autor: str = "SISTEMA") -> NotaInformativa:
        if tipo not in TIPOS_DE_NOTA:
            raise DadoInvalido(f"Tipo invalido. Use um de {list(TIPOS_DE_NOTA)}.")
        if not mensagem.strip():
            raise DadoInvalido("A mensagem da nota e' obrigatoria.")
        with self._trava:
            nota = NotaInformativa(id=len(self._notas) + 1, tipo=tipo,
                                   mensagem=f"[{autor}] {mensagem.strip()}")
            self._notas.append(nota)
            return nota

    def listar(self, desde: int = 0) -> List[NotaInformativa]:
        with self._trava:
            return [n for n in self._notas if n.id > desde]

class Aplicacao:
    def __init__(self, duracao_segundos: int = 300) -> None:
        self.autenticacao = ServicoAutenticacao()
        self.sessoes = RegistroDeSessoes()
        self.urna = ServicoVotacao(duracao_segundos)
        self.painel = PainelDeNotas()

def aplicacao_de_exemplo(duracao_segundos: int = 300) -> Aplicacao:
    app = Aplicacao(duracao_segundos)
    for numero, nome, partido in [(13, "Ana Ribeiro", "PARTIDO A"),
                                  (22, "Bruno Castro", "PARTIDO B"),
                                  (45, "Carla Menezes", "PARTIDO C"),
                                  (99, "Voto Nulo", "-")]:
        app.urna.adicionar_candidato(numero, nome, partido)
    app.autenticacao.cadastrar(Eleitor(nome="Kleyton", login="kleyton", senha="123", titulo="0001"))
    app.autenticacao.cadastrar(Eleitor(nome="Mariana", login="mariana", senha="123", titulo="0002"))
    app.autenticacao.cadastrar(Eleitor(nome="Joao", login="joao", senha="123", titulo="0003"))
    app.autenticacao.cadastrar(Administrador(nome="Prof. Rafael", login="admin",
                                             senha="admin", matricula="A001"))
    return app
