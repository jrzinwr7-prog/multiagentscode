"""Tipos centrais do SuperAgente."""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

Emit = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass
class AgentSpec:
    id: str
    name: str
    provider: str
    model: str
    tier: int = 2
    persona: str = "Analista"
    demo: bool = False

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "provider": self.provider,
            "model": self.model,
            "tier": self.tier,
            "persona": self.persona,
            "demo": self.demo,
        }


@dataclass
class Subtask:
    id: str
    title: str
    brief: str = ""
    owner: str = ""


@dataclass
class Plan:
    subtasks: list[Subtask] = field(default_factory=list)
    research_queries: list[str] = field(default_factory=list)
    criteria: list[str] = field(default_factory=list)
    strategy: str = ""


@dataclass
class RunOptions:
    agents: int = 3
    depth: str = "padrao"
    research: str = "auto"  # auto | on | off
    debate_rounds: int = 1
    roster: list[str] = field(default_factory=list)  # "provider:model"
    max_tokens: int = 1400
    temperature: float = 0.6
    verify: bool = True


@dataclass
class RunState:
    id: str
    question: str
    options: RunOptions
    started: float = field(default_factory=time.time)
    agents: list[AgentSpec] = field(default_factory=list)
    plan: Plan | None = None
    answers: dict[str, str] = field(default_factory=dict)
    reviews: dict[str, str] = field(default_factory=dict)
    debate: dict[str, str] = field(default_factory=dict)
    final: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    sources: list[dict[str, str]] = field(default_factory=list)
    demo: bool = False
    ok: bool = False
    error: str = ""
    usage: dict[str, int] = field(default_factory=dict)

    @classmethod
    def new(cls, question: str, options: RunOptions) -> "RunState":
        return cls(id=uuid.uuid4().hex[:12], question=question, options=options)

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "question": self.question,
            "options": self.options.__dict__,
            "agents": [a.public() for a in self.agents],
            "plan": (
                {
                    "strategy": self.plan.strategy,
                    "criteria": self.plan.criteria,
                    "research_queries": self.plan.research_queries,
                    "subtasks": [s.__dict__ for s in self.plan.subtasks],
                }
                if self.plan
                else None
            ),
            "answers": self.answers,
            "reviews": self.reviews,
            "debate": self.debate,
            "final": self.final,
            "meta": self.meta,
            "sources": self.sources,
            "demo": self.demo,
            "ok": self.ok,
            "error": self.error,
            "usage": self.usage,
            "elapsed": round(time.time() - self.started, 1),
        }


DEPTHS = {
    "rapido": {
        "label": "Rápido",
        "desc": "Planeja, responde em paralelo e sintetiza. ~30s.",
        "review": False,
        "debate": 0,
        "verify": False,
    },
    "padrao": {
        "label": "Padrão",
        "desc": "Planeja, responde, revisa cruzado e sintetiza. ~1min.",
        "review": True,
        "debate": 0,
        "verify": True,
    },
    "profundo": {
        "label": "Profundo",
        "desc": "Tudo do padrão + debate entre IAs + verificação final. ~2-3min.",
        "review": True,
        "debate": 1,
        "verify": True,
    },
}
