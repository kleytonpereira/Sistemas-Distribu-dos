from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any, Dict, Iterable, List

from comum.pubsub.mensagem import Evento

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    topico    TEXT NOT NULL,
    corpo     TEXT NOT NULL,
    timestamp REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS assinaturas (
    cliente TEXT NOT NULL,
    padrao  TEXT NOT NULL,
    PRIMARY KEY (cliente, padrao)
);
CREATE TABLE IF NOT EXISTS pendentes (
    cliente   TEXT NOT NULL,
    evento_id INTEGER NOT NULL,
    PRIMARY KEY (cliente, evento_id)
);
CREATE INDEX IF NOT EXISTS idx_pendentes_evento ON pendentes (evento_id);
"""

class Armazenamento:
    def __init__(self, caminho: str = ":memory:") -> None:
        self.caminho = caminho
        self._trava = threading.RLock()
        self._bd = sqlite3.connect(caminho, check_same_thread=False,
                                   isolation_level=None)
        if caminho != ":memory:":
            self._bd.execute("PRAGMA journal_mode=WAL")
            self._bd.execute("PRAGMA synchronous=NORMAL")
        self._bd.executescript(_ESQUEMA)

    def fechar(self) -> None:
        with self._trava:
            self._bd.close()

    def adicionar_assinatura(self, cliente: str, padrao: str) -> None:
        with self._trava:
            self._bd.execute(
                "INSERT OR IGNORE INTO assinaturas (cliente, padrao) VALUES (?, ?)",
                (cliente, padrao))

    def remover_assinatura(self, cliente: str, padrao: str) -> None:
        with self._trava:
            self._bd.execute(
                "DELETE FROM assinaturas WHERE cliente = ? AND padrao = ?",
                (cliente, padrao))

    def todas_assinaturas(self) -> Dict[str, List[str]]:
        with self._trava:
            linhas = self._bd.execute(
                "SELECT cliente, padrao FROM assinaturas ORDER BY cliente, padrao"
            ).fetchall()
        resultado: Dict[str, List[str]] = {}
        for cliente, padrao in linhas:
            resultado.setdefault(cliente, []).append(padrao)
        return resultado

    def reter(self, topico: str, corpo: Dict[str, Any],
              destinatarios: Iterable[str]) -> Evento:
        instante = time.time()
        texto = json.dumps(corpo, ensure_ascii=False)
        with self._trava:
            self._bd.execute("BEGIN")
            try:
                cursor = self._bd.execute(
                    "INSERT INTO eventos (topico, corpo, timestamp) VALUES (?, ?, ?)",
                    (topico, texto, instante))
                evento_id = cursor.lastrowid
                self._bd.executemany(
                    "INSERT INTO pendentes (cliente, evento_id) VALUES (?, ?)",
                    [(cliente, evento_id) for cliente in destinatarios])
                self._bd.execute("COMMIT")
            except Exception:
                self._bd.execute("ROLLBACK")
                raise
        return Evento(id=evento_id, topico=topico, corpo=corpo, timestamp=instante)

    def pendentes(self, cliente: str) -> List[Evento]:
        with self._trava:
            linhas = self._bd.execute(
                "SELECT e.id, e.topico, e.corpo, e.timestamp "
                "FROM pendentes p JOIN eventos e ON e.id = p.evento_id "
                "WHERE p.cliente = ? ORDER BY e.id", (cliente,)).fetchall()
        return [Evento(id=i, topico=t, corpo=json.loads(c), timestamp=ts, reentrega=True)
                for i, t, c, ts in linhas]

    def contar_pendentes(self, cliente: str) -> int:
        with self._trava:
            (total,) = self._bd.execute(
                "SELECT COUNT(*) FROM pendentes WHERE cliente = ?", (cliente,)
            ).fetchone()
        return total

    def confirmar(self, cliente: str, evento_id: int) -> None:
        with self._trava:
            self._bd.execute(
                "DELETE FROM pendentes WHERE cliente = ? AND evento_id = ?",
                (cliente, evento_id))
            self._bd.execute(
                "DELETE FROM eventos WHERE id = ? AND NOT EXISTS "
                "(SELECT 1 FROM pendentes WHERE evento_id = ?)",
                (evento_id, evento_id))
