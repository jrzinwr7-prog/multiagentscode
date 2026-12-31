"""Porta de entrada única para chamadas de modelo: real ou simulado."""
from __future__ import annotations

from typing import Any

from .config import Settings
from .demo import DemoClient
from .llm import DeltaCb, LLMClient, LLMResult
from .models import AgentSpec


class Gateway:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.real = LLMClient(settings)
        self.demo = DemoClient(settings)

    async def aclose(self) -> None:
        await self.real.aclose()

    async def chat(
        self,
        agent: AgentSpec,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        on_delta: DeltaCb | None = None,
        kind: str = "",
        hint: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> LLMResult:
        client = self.demo if agent.demo else self.real
        return await client.chat(
            agent,
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
            on_delta=on_delta,
            kind=kind,
            hint=hint,
            timeout=timeout,
        )

    async def list_models(self, slug: str) -> list[str]:
        return await self.real.list_models(slug)
