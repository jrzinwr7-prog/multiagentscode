"""
Montagem do elenco (roster): quem são as IAs convocadas para o conselho.

Objetivo: diversidade máxima (provedores diferentes, famílias diferentes) e
capacidade máxima dentro do que você tem de chave grátis.
"""
from __future__ import annotations

import random

from .catalog import PROVIDER_MAP, Provider, default_model, resolve_provider
from .config import Settings
from .models import AgentSpec

PERSONAS = [
    "Estrategista",
    "Pesquisador",
    "Engenheiro",
    "Crítico",
    "Analista de dados",
    "Advogado do diabo",
    "Redator",
    "Arquiteto de sistemas",
]

DEMO_MODELS = [
    ("demo-razão", 3),
    ("demo-síntese", 3),
    ("demo-crítica", 2),
    ("demo-veloz", 1),
]


def short_model(model: str) -> str:
    name = model.split("/")[-1]
    name = name.replace(":free", "").replace("-instruct", "").replace("-Instruct", "")
    if len(name) > 26:
        name = name[:24] + "…"
    return name


def make_agent(idx: int, provider: Provider, model: str, tier: int, demo: bool = False) -> AgentSpec:
    persona = PERSONAS[idx % len(PERSONAS)]
    if demo:
        name = f"Simulado · {model}"
    else:
        name = f"{provider.name} · {short_model(model)}"
    return AgentSpec(
        id=f"a{idx + 1}",
        name=name,
        provider=provider.slug if provider else "demo",
        model=model,
        tier=tier,
        persona=persona,
        demo=demo,
    )


def demo_roster(count: int = 3) -> list[AgentSpec]:
    class _FakeProvider:
        slug = "demo"

        class name:  # noqa: N801
            pass

    agents: list[AgentSpec] = []
    for i in range(min(count, len(DEMO_MODELS))):
        model, tier = DEMO_MODELS[i]
        a = AgentSpec(
            id=f"a{i + 1}",
            name=f"Simulado {i + 1} · {model.replace('demo-', '')}",
            provider="demo",
            model=model,
            tier=tier,
            persona=PERSONAS[i % len(PERSONAS)],
            demo=True,
        )
        agents.append(a)
    return agents


def build_roster(
    settings: Settings,
    count: int,
    explicit: list[str] | None = None,
    usable: set[str] | None = None,
) -> list[AgentSpec]:
    """Monta o elenco a partir das chaves disponíveis e dos provedores que respondem.

    `usable` vem da sonda de conectividade: provedor com chave mas sem rede
    (sandbox, firewall, chave errada) não entra no elenco automático.
    """
    count = max(2, min(count, settings.max_agents))
    explicit = [e for e in (explicit or []) if e]

    if explicit:
        agents: list[AgentSpec] = []
        for i, spec in enumerate(explicit[:count]):
            if ":" in spec:
                slug, model = spec.split(":", 1)
            else:
                slug, model = spec, ""
            provider = resolve_provider(slug)
            if provider is None:
                continue
            model = model.strip() or (default_model(provider) or provider.models[0]).id
            tier = next((m.tier for m in provider.models if m.id == model), 2)
            agents.append(make_agent(i, provider, model, tier))
        if agents:
            return agents

    configured: list[Provider] = []
    for p in PROVIDER_MAP.values():
        if p.slug in ("ollama",):
            continue  # local só entra se for explícito
        if p.requires_key and settings.has_keys(p.slug) and (usable is None or p.slug in usable):
            configured.append(p)

    if not configured:
        return demo_roster(count)

    random.shuffle(configured)
    # ordena por "melhor modelo disponível" para começar com os mais fortes,
    # mas mantendo variedade de provedores
    configured.sort(key=lambda p: -(default_model(p) or p.models[0]).tier)

    picks: list[tuple[Provider, str, int]] = []
    depth_level = 3
    while len(picks) < count and depth_level >= 1:
        for p in configured:
            if len(picks) >= count:
                break
            for m in p.models:
                if m.tier == depth_level and all(picks[i][1] != m.id or picks[i][0].slug != p.slug for i in range(len(picks))):
                    picks.append((p, m.id, m.tier))
                    break
        depth_level -= 1
    # se ainda faltar (poucos provedores), repete provedores com outros modelos
    if len(picks) < count:
        for p in configured:
            for m in p.models:
                if len(picks) >= count:
                    break
                if any(pk[0].slug == p.slug and pk[1] == m.id for pk in picks):
                    continue
                picks.append((p, m.id, m.tier))

    agents = []
    for i, (p, model, tier) in enumerate(picks[:count]):
        agents.append(make_agent(i, p, model, tier))
    return agents or demo_roster(count)
