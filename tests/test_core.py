"""Testes do núcleo: parsing, cliente HTTP, roster e orquestração."""
from __future__ import annotations

import asyncio
import json

import pytest

from superagente import prompts
from superagente.gateway import Gateway
from superagente.llm import LLMClient, LLMError, extract_json, strip_code_fences
from superagente.models import AgentSpec, DEPTHS, RunOptions, RunState
from superagente.orchestrator import Council, parse_plan, split_meta
from superagente.research import html_to_text, Result, WebResearcher
from superagente.roster import build_roster, demo_roster, short_model


# ------------------------------------------------------------------ parsing
@pytest.mark.parametrize(
    "raw",
    [
        '{"a": 1}',
        '```json\n{"a": 1}\n```',
        'Claro! Aqui está:\n{"a": 1}\nespero que ajude',
        'preâmbulo ```{"a": 1}``` fim',
    ],
)
def test_extract_json(raw):
    assert extract_json(raw) == {"a": 1}


def test_extract_json_invalid():
    with pytest.raises(ValueError):
        extract_json("nada de json aqui")


def test_strip_code_fences():
    assert strip_code_fences("```md\nolá\n```") == "olá"


def test_parse_plan_pt_and_fallbacks():
    agents = demo_roster(3)
    plan = parse_plan(
        json.dumps(
            {
                "estrategia": "dividir",
                "criterios": ["a", "b"],
                "pesquisa": ["q1", "q2"],
                "tarefas": [
                    {"titulo": "Primeira", "descricao": "fazer", "owner": "a2"},
                    {"title": "Segunda", "owner": "inexistente"},
                ],
            }
        ),
        agents,
    )
    assert plan.strategy == "dividir"
    assert len(plan.subtasks) == 2
    assert plan.subtasks[0].owner == "a2"
    assert plan.subtasks[1].owner in {a.id for a in agents}
    assert plan.criteria == ["a", "b"]


def test_parse_plan_garbage_generates_one_task_per_agent():
    agents = demo_roster(2)
    plan = parse_plan("desculpe, não consegui", agents)
    assert len(plan.subtasks) == len(agents)
    assert all(t.owner in {a.id for a in agents} for t in plan.subtasks)


def test_split_meta():
    text = (
        "resposta útil\n\n```meta\n"
        + json.dumps({"confianca": 77, "concordancias": ["x"]})
        + "\n```"
    )
    body, meta = split_meta(text)
    assert meta["confianca"] == 77
    assert "```" not in body and "resposta útil" in body


def test_split_meta_absent():
    body, meta = split_meta("só texto")
    assert body == "só texto" and meta == {}


# ------------------------------------------------------------------ roster
def test_demo_roster_marks_demo():
    agents = demo_roster(4)
    assert len(agents) == 4
    assert all(a.demo and a.provider == "demo" for a in agents)
    assert len({a.persona for a in agents}) == 4


def test_build_roster_falls_back_to_demo(settings):
    # nenhum provedor passou na sonda de conectividade → elenco simulado
    agents = build_roster(settings, 3, usable=set())
    assert all(a.demo for a in agents), "sem provedores utilizáveis deve cair em demo"


def test_short_model():
    assert short_model("meta-llama/Llama-3.3-70B-Instruct").startswith("Llama-3.3-70B")
    assert len(short_model("x" * 60)) <= 27


# ------------------------------------------------------------------ pesquisa
def test_html_to_text():
    html = "<html><head><style>x{}</style></head><body><h1>Título</h1><p>Olá <b>mundo</b> &amp; cia</p><script>var x=1</script></body></html>"
    text = html_to_text(html)
    assert "Título" in text and "Olá mundo & cia" in text
    assert "var x" not in text and "x{}" not in text


def test_ddg_parse():
    page = """
    <a rel="nofollow" class="result-link" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexemplo.com%2Fa">Exemplo A</a>
    <td class="result-snippet">trecho do resultado</td>
    """
    out = WebResearcher._parse_ddg(page)
    assert out and out[0].url == "https://exemplo.com/a"
    assert out[0].title == "Exemplo A"


@pytest.mark.asyncio
async def test_dossier_without_network(settings):
    researcher = WebResearcher(settings)
    researcher.search = lambda q: asyncio.sleep(0, result=[])  # type: ignore[assignment]
    d = await researcher.build_dossier(["teste"])
    assert d.ok is False and "nenhum buscador" in d.note
    await researcher.aclose()


@pytest.mark.asyncio
async def test_dossier_with_results(settings):
    researcher = WebResearcher(settings)

    async def fake_search(q):
        return [Result("Fonte 1", "https://exemplo.com/1", "resumo")]

    async def fake_fetch(url, limit=5000):
        return "conteúdo relevante " * 40

    researcher.search = fake_search  # type: ignore[assignment]
    researcher.fetch = fake_fetch  # type: ignore[assignment]
    events = []

    async def emit(ev):
        events.append(ev)

    d = await researcher.build_dossier(["teste"], emit=emit)
    assert d.ok and d.sources and "exemplo.com/1" in d.text
    assert any(e["type"] == "research_sources" for e in events)
    await researcher.aclose()


# ------------------------------------------------------------------ cliente HTTP real
@pytest.mark.asyncio
async def test_llm_streaming(fake_server, settings):
    client = LLMClient(settings)
    agent = AgentSpec(id="a1", name="Fake", provider="fake", model="fake-a")
    chunks = []

    async def on_delta(text, channel):
        chunks.append(text)

    res = await client.chat(agent, [{"role": "user", "content": "oi"}], on_delta=on_delta, kind="answer")
    assert res.ok, res.error
    assert "Resposta do agente falso" in res.text
    assert len(chunks) >= 3, "deve chegar em pedaços (streaming)"
    await client.aclose()


@pytest.mark.asyncio
async def test_llm_retry_on_429(fake_server, settings):
    fake_server.httpd.fail_next = 1  # type: ignore[attr-defined]
    client = LLMClient(settings)
    agent = AgentSpec(id="a1", name="Fake", provider="fake", model="fake-a")
    res = await client.chat(agent, [{"role": "user", "content": "oi"}])
    assert res.ok and res.attempts >= 2, res.error
    await client.aclose()


@pytest.mark.asyncio
async def test_llm_without_key(settings, monkeypatch):
    monkeypatch.delenv("FAKE_API_KEY", raising=False)
    client = LLMClient(settings)
    agent = AgentSpec(id="a1", name="Fake", provider="groq", model="llama-3.3-70b-versatile")
    res = await client.chat(agent, [{"role": "user", "content": "oi"}])
    assert not res.ok and "chave" in res.error.lower()
    await client.aclose()


@pytest.mark.asyncio
async def test_list_models(fake_server, settings):
    client = LLMClient(settings)
    models = await client.list_models("fake")
    assert models == ["fake-a", "fake-b"]
    await client.aclose()


# ------------------------------------------------------------------ orquestração
async def _collect(state, council):
    events = []

    async def emit(ev):
        events.append(ev)

    await council.run(state, emit)
    return events


@pytest.mark.asyncio
async def test_council_demo_full(settings):
    settings.demo = "on"
    gateway = Gateway(settings)
    council = Council(settings, gateway, researcher=None)
    state = RunState.new("Como organizar o lançamento de um produto?", RunOptions(agents=3, depth="profundo"))
    state.agents = demo_roster(3)
    state.demo = True

    events = await _collect(state, council)

    types = [e["type"] for e in events]
    assert "plan" in types and "final" in types and "done" in types
    assert state.ok and len(state.final) > 200
    assert state.answers and state.reviews, "deve haver entregas e críticas"
    assert state.meta.get("confianca")
    assert events[-1]["type"] == "done" and events[-1]["ok"] is True
    await gateway.aclose()


@pytest.mark.asyncio
async def test_council_real_http_path(fake_server, settings):
    settings.demo = "off"
    gateway = Gateway(settings)
    council = Council(settings, gateway, researcher=None)
    state = RunState.new("Pergunta de teste?", RunOptions(agents=2, depth="padrao"))
    state.agents = build_roster(settings, 2, explicit=["fake:fake-a", "fake:fake-b"], usable={"fake"})
    assert not any(a.demo for a in state.agents)

    events = await _collect(state, council)
    types = [e["type"] for e in events]

    assert "agent_start" in types and "delta" in types
    assert state.answers, "agentes reais devem responder"
    assert "Resposta final do juiz" in state.final
    assert state.meta.get("confianca") == 88
    assert "verify" in types
    assert state.ok

    plan_events = [e for e in events if e["type"] == "plan"]
    assert plan_events and len(plan_events[0]["subtasks"]) == 2
    await gateway.aclose()


@pytest.mark.asyncio
async def test_council_reports_error_when_everything_fails(settings, monkeypatch):
    settings.demo = "off"
    gateway = Gateway(settings)
    council = Council(settings, gateway, researcher=None)
    state = RunState.new("Pergunta?", RunOptions(agents=2, depth="rapido"))
    state.agents = build_roster(settings, 2, explicit=["groq:llama-3.3-70b-versatile", "gemini:gemini-2.0-flash"])
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    events = await _collect(state, council)
    assert not state.ok
    assert any(e["type"] == "error" for e in events)
    await gateway.aclose()


@pytest.mark.asyncio
async def test_depth_rapido_skips_review_and_debate(fake_server, settings):
    settings.demo = "off"
    gateway = Gateway(settings)
    council = Council(settings, gateway, researcher=None)
    state = RunState.new("Pergunta?", RunOptions(agents=2, depth="rapido"))
    state.agents = build_roster(settings, 2, explicit=["fake:fake-a", "fake:fake-b"], usable={"fake"})
    events = await _collect(state, council)
    assert not state.reviews
    assert not state.debate
    assert state.final
    await gateway.aclose()


def test_depths_are_sane():
    assert set(DEPTHS) == {"rapido", "padrao", "profundo"}
    assert DEPTHS["rapido"]["debate"] == 0 < DEPTHS["profundo"]["debate"]


def test_prompts_include_question():
    agents = demo_roster(2)
    msgs = prompts.planner_messages("pergunta X", agents, RunOptions(), False)
    assert "pergunta X" in msgs[1]["content"] and "JSON" in msgs[0]["content"]
    am = prompts.answer_messages(agents[0], "pergunta X", None, [], "dossiê Y")
    assert "pergunta X" in am[1]["content"] and "dossiê Y" in am[1]["content"]
