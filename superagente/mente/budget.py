"""
Orçamento em 4 dimensões + timebox por fase.

É isto que faz uma sessão de 20 minutos terminar em 20 minutos. Nenhuma fase
decide sozinha quanto tempo quer: o orçamento manda, e a fase que estourar é
cortada (nunca esticada).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

# fração do orçamento de tempo que cada fase pode consumir
TIMEBOX = {
    "plano": 0.075,
    "pesquisa": 0.175,
    "execucao": 0.45,
    "tribunal": 0.075,
    "debate": 0.125,
    "juiz": 0.075,
    "auditoria": 0.05,
    "consolidacao": 0.05,
}

# quando o tempo/tokens passam disso, a sessão entra em modo fechamento
LIMITE_FECHAMENTO = 0.80


@dataclass
class Orcamento:
    tokens: int = 350_000
    chamadas: int = 180
    segundos: int = 1200
    plugins: int = 2

    def dict(self) -> dict:
        return {"tokens": self.tokens, "chamadas": self.chamadas, "segundos": self.segundos, "plugins": self.plugins}

    @classmethod
    def de_dict(cls, d: dict | None) -> "Orcamento":
        d = d or {}
        return cls(
            tokens=int(d.get("tokens", 350_000)),
            chamadas=int(d.get("chamadas", 180)),
            segundos=int(d.get("segundos", 1200)),
            plugins=int(d.get("plugins", 2)),
        )


@dataclass
class Consumo:
    tokens: int = 0
    chamadas: int = 0
    plugins: int = 0
    iniciado_em: float = field(default_factory=time.time)
    fase_inicio: float = field(default_factory=time.time)

    def segundos(self) -> float:
        return round(time.time() - self.iniciado_em, 1)

    def dict(self) -> dict:
        return {
            "tokens": self.tokens,
            "chamadas": self.chamadas,
            "plugins": self.plugins,
            "segundos": self.segundos(),
        }

    @classmethod
    def de_dict(cls, d: dict | None, iniciado_em: float | None = None) -> "Consumo":
        d = d or {}
        c = cls(
            tokens=int(d.get("tokens", 0)),
            chamadas=int(d.get("chamadas", 0)),
            plugins=int(d.get("plugins", 0)),
        )
        if iniciado_em:
            c.iniciado_em = iniciado_em
        elif d.get("segundos"):
            c.iniciado_em = time.time() - float(d["segundos"])
        return c


class Controle:
    """Decide o que ainda dá para fazer, dado o orçamento e o relógio."""

    def __init__(self, orcamento: Orcamento, consumo: Consumo):
        self.o = orcamento
        self.c = consumo

    # ------------------------------------------------------------------ consultas
    def fracao_tempo(self) -> float:
        return min(1.0, self.c.segundos() / max(1, self.o.segundos))

    def fracao_tokens(self) -> float:
        return min(1.0, self.c.tokens / max(1, self.o.tokens))

    def fracao(self) -> float:
        return max(self.fracao_tempo(), self.fracao_tokens())

    def esgotado(self) -> bool:
        return self.fracao() >= 1.0 or self.c.chamadas >= self.o.chamadas

    def em_fechamento(self) -> bool:
        return self.fracao() >= LIMITE_FECHAMENTO or self.c.chamadas >= int(self.o.chamadas * LIMITE_FECHAMENTO)

    def restante_fase(self, fase: str) -> float:
        """Segundos que ainda restam para esta fase (nunca negativo)."""
        fatia = self.o.segundos * TIMEBOX.get(fase, 0.1)
        gasto = time.time() - self.c.fase_inicio
        return max(0.0, fatia - gasto)

    def fase_estourou(self, fase: str) -> bool:
        return self.restante_fase(fase) <= 0.0

    def pode_chamar(self, fase: str) -> bool:
        return not self.esgotado() and not self.fase_estourou(fase)

    def marcar_fase(self) -> None:
        self.c.fase_inicio = time.time()

    def registrar_chamada(self, tokens_in: int = 0, tokens_out: int = 0) -> None:
        self.c.chamadas += 1
        self.c.tokens += int(tokens_in) + int(tokens_out)

    def registrar_plugin(self) -> None:
        self.c.plugins += 1

    def pode_plugin(self) -> bool:
        return self.c.plugins < self.o.plugins and not self.em_fechamento()

    def resumo(self) -> dict:
        return {
            "orcamento": self.o.dict(),
            "consumo": self.c.dict(),
            "fracao": round(self.fracao(), 3),
            "fechamento": self.em_fechamento(),
            "esgotado": self.esgotado(),
        }

    def timeout_chamada(self) -> float:
        """Nunca deixa uma chamada comer o resto da sessão."""
        return max(20.0, min(120.0, self.o.segundos - self.c.segundos() - 10))
