"""
CLI do SuperAgente — o mesmo conselho, sem navegador.

    python -m superagente.cli "minha pergunta"
    python -m superagente.cli "pergunta" --agentes 4 --profundidade profundo
    python -m superagente.cli --provedores
"""
from __future__ import annotations

import argparse
import asyncio
import sys

from .catalog import PROVIDERS
from .config import SETTINGS
from .gateway import Gateway
from .models import DEPTHS, RunOptions, RunState
from .orchestrator import Council
from .research import WebResearcher
from .roster import build_roster

DIM = "\033[2m"
BOLD = "\033[1m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
MAGENTA = "\033[35m"
RESET = "\033[0m"


def banner() -> None:
    print(f"{MAGENTA}{BOLD}SUPERAGENTE{RESET} {DIM}· conselho de IAs gratuitas{RESET}")


def list_providers() -> None:
    banner()
    print()
    for p in PROVIDERS:
        keys = SETTINGS.keys_for(p.slug)
        status = f"{GREEN}✓ {len(keys)} chave(s){RESET}" if keys else (
            f"{YELLOW}sem chave necessária{RESET}" if not p.requires_key else f"{DIM}não configurado{RESET}"
        )
        print(f"  {BOLD}{p.slug:<14}{RESET} {status}")
        print(f"  {DIM}{p.name} · {p.free_note}{RESET}")
        if p.console:
            print(f"  {DIM}chave: {p.console}{RESET}")
        for m in p.models[:4]:
            print(f"    {DIM}· {m.id}{'  ★' if m.tier >= 3 else ''}{RESET}")
        print()


async def run_cli(question: str, args: argparse.Namespace) -> int:
    banner()
    settings = SETTINGS
    gateway = Gateway(settings)
    researcher = WebResearcher(settings) if args.pesquisa != "off" else None
    council = Council(settings, gateway, researcher)

    agents = build_roster(settings, args.agentes)
    demo = all(a.demo for a in agents)
    opts = RunOptions(
        agents=len(agents),
        depth=args.profundidade,
        research=args.pesquisa,
        debate_rounds=args.debate,
    )
    state = RunState.new(question, opts)
    state.agents = agents
    state.demo = demo

    print()
    print(f"{BOLD}pergunta:{RESET} {question}")
    print(f"{DIM}elenco: " + " | ".join(a.name for a in agents) + f"{RESET}")
    if demo:
        print(f"{YELLOW}modo demo (sem chaves) — configure .env para usar IAs reais{RESET}")
    print(f"{DIM}profundidade: {DEPTHS[args.profundidade]['label']}{RESET}\n")

    current: dict[str, str] = {}

    def line(text: str, *codes: str) -> None:
        sys.stdout.write("".join(codes) + text + RESET + "\n")
        sys.stdout.flush()

    async def emit(ev: dict) -> None:
        t = ev.get("type")
        if t == "phase":
            label = ev.get("label", "")
            status = ev.get("status")
            if status in ("running", "done", "warn", "skip"):
                mark = {"running": "›", "done": "✓", "warn": "!", "skip": "–"}[status]
                line(f"  {mark} {label}: {ev.get('detail', '')}", DIM)
        elif t == "plan":
            line("\nplano:", BOLD)
            for st in ev.get("subtasks", []):
                line(f"  · [{st['owner']}] {st['title']}", DIM)
        elif t == "agent_start":
            current[f"{ev['stage']}:{ev['agent']['id']}"] = ""
            line(f"\n{ev['agent']['name']} ({ev['agent']['persona']})", CYAN, BOLD)
        elif t == "delta" and ev.get("channel") == "content":
            key = f"{ev['stage']}:{ev['agent']}"
            current[key] = current.get(key, "") + ev["text"]
            sys.stdout.write(ev["text"])
            sys.stdout.flush()
        elif t == "agent_done":
            if ev.get("ok"):
                sys.stdout.write(f"\n{DIM}   ({ev['elapsed']}s){RESET}\n")
            else:
                line(f"\n   falhou: {ev.get('error')}", RED)
        elif t == "dossier":
            line(f"\npesquisa: {ev.get('note')} ({ev.get('chars')} chars)", DIM)
        elif t == "verify":
            level = GREEN if ev.get("ok") else YELLOW
            line(f"\nauditoria: {'aprovada' if ev.get('ok') else 'com ressalvas'} ({ev.get('by')})", level)
            for p in ev.get("problems", []):
                line(f"   - {p}", DIM)
        elif t == "notice":
            line(f"aviso: {ev.get('msg')}", YELLOW)
        elif t == "error":
            line(f"erro: {ev.get('msg')}", RED)

    await council.run(state, emit)

    print()
    print("═" * 74)
    print(f"{BOLD}{MAGENTA}RESPOSTA FINAL{RESET}")
    print("═" * 74)
    print(state.final or "(sem resposta)")
    meta = state.meta or {}
    if meta.get("confianca"):
        print(f"\n{DIM}confiança: {meta['confianca']}%{RESET}")
    for key, label in (("discordancias", "discordâncias"), ("lacunas", "lacunas")):
        items = meta.get(key) or []
        if items:
            print(f"{DIM}{label}: " + "; ".join(str(i) for i in items) + RESET)
    print(f"{DIM}tempo: {state.usage.get('seconds', 0)}s · agentes: {len(state.agents)}{RESET}")

    await gateway.aclose()
    if researcher:
        await researcher.aclose()
    return 0 if state.ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="superagente",
        description="Convocа um conselho de IAs gratuitas para resolver uma tarefa.",
    )
    parser.add_argument("pergunta", nargs="*", help="o que você quer resolver")
    parser.add_argument("-a", "--agentes", type=int, default=SETTINGS.default_agents, help="tamanho do conselho (2-6)")
    parser.add_argument(
        "-p", "--profundidade", choices=list(DEPTHS.keys()), default=SETTINGS.default_depth, help="rapido | padrao | profundo"
    )
    parser.add_argument("--pesquisa", choices=["auto", "on", "off"], default="auto", help="pesquisa web")
    parser.add_argument("--debate", type=int, default=1, help="rodadas de debate (0-2)")
    parser.add_argument("--provedores", action="store_true", help="lista provedores e status das chaves")
    parser.add_argument("--servidor", action="store_true", help="sobe a interface web em vez do CLI")
    args = parser.parse_args(argv)

    if args.servidor:
        from .server import main as serve

        serve()
        return 0
    if args.provedores:
        list_providers()
        return 0

    question = " ".join(args.pergunta).strip()
    if not question:
        parser.print_help()
        return 2
    return asyncio.run(run_cli(question, args))


if __name__ == "__main__":
    raise SystemExit(main())
