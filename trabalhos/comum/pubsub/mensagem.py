from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict

_SEGMENTO = r"[A-Za-z0-9_\-]+"
_TOPICO = re.compile(rf"^{_SEGMENTO}(\.{_SEGMENTO})*$")
_PADRAO = re.compile(rf"^(({_SEGMENTO}|\*)(\.({_SEGMENTO}|\*))*)?(\.?#)?$")

class ErroPubSub(Exception):
    pass

class ErroBrokerIndisponivel(ErroPubSub):
    pass

@dataclass
class Evento:
    id: int
    topico: str
    corpo: Dict[str, Any]
    timestamp: float = field(default_factory=time.time)
    reentrega: bool = False

    def para_quadro(self) -> Dict[str, Any]:
        return {
            "tipo": "ENTREGA",
            "id": self.id,
            "topico": self.topico,
            "corpo": self.corpo,
            "timestamp": self.timestamp,
            "reentrega": self.reentrega,
        }

    @staticmethod
    def de_quadro(quadro: Dict[str, Any]) -> "Evento":
        return Evento(
            id=int(quadro["id"]),
            topico=quadro["topico"],
            corpo=quadro.get("corpo", {}),
            timestamp=float(quadro.get("timestamp", 0.0)),
            reentrega=bool(quadro.get("reentrega", False)),
        )

def validar_topico(topico: str) -> str:
    if not isinstance(topico, str) or not _TOPICO.match(topico):
        raise ErroPubSub(f"Topico invalido: {topico!r}. Use palavras separadas por '.'.")
    return topico

def validar_padrao(padrao: str) -> str:
    if not isinstance(padrao, str) or not padrao or not _PADRAO.match(padrao):
        raise ErroPubSub(f"Padrao invalido: {padrao!r}. '*' = um nivel, '#' = o resto.")
    if "#" in padrao and not (padrao == "#" or padrao.endswith(".#")):
        raise ErroPubSub(f"Padrao invalido: {padrao!r}. '#' so' pode ser o ultimo nivel.")
    return padrao

def casa(padrao: str, topico: str) -> bool:
    p = padrao.split(".")
    t = topico.split(".")
    for i, segmento in enumerate(p):
        if segmento == "#":
            return True
        if i >= len(t):
            return False
        if segmento != "*" and segmento != t[i]:
            return False
    return len(p) == len(t)
