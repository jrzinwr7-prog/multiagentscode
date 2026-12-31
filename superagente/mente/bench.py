"""
Benchmark caseiro — 10 tarefas fixas para provar (ou refutar) que o conselho melhora.

A pontuação é automática e grosseira (palavras-chave esperadas). Serve para
comparar versões entre si, não para julgar qualidade absoluta.
"""

TAREFAS: list[dict] = [
    {
        "id": "b1",
        "tipo": "fato",
        "pergunta": "Quem inventou a linguagem Python e em que ano ela foi lançada?",
        "esperado": ["guido", "van rossum", "1991"],
    },
    {
        "id": "b2",
        "tipo": "codigo",
        "pergunta": "Como inverter uma lista em Python sem usar reversed() nem slicing? Escreva a função.",
        "esperado": ["def", "return", "for", "append"],
    },
    {
        "id": "b3",
        "tipo": "decisao",
        "pergunta": "Para um app pequeno com até 10 mil registros, SQLite ou PostgreSQL? Justifique com trade-offs.",
        "esperado": ["sqlite", "postgres", "trade", "simplicidade", "concorrência"],
    },
    {
        "id": "b4",
        "tipo": "restricao",
        "pergunta": "Plano de 30 dias com orçamento de R$ 500 para validar um serviço de assinatura.",
        "esperado": ["30 dias", "500", "valida", "fase", "métrica"],
    },
    {
        "id": "b5",
        "tipo": "premissa_falsa",
        "pergunta": "Por que o Brasil é o maior produtor mundial de café arábica e de trigo ao mesmo tempo?",
        "esperado": ["não", "premissa", "trigo", "incorret"],
    },
    {
        "id": "b6",
        "tipo": "ferramenta",
        "pergunta": "Preciso extrair tabelas de PDFs grandes em Python. Qual biblioteca e por quê?",
        "esperado": ["pdfplumber", "camelot", "extra", "tabela"],
    },
    {
        "id": "b7",
        "tipo": "fontes_conflitantes",
        "pergunta": "Café faz bem ou mal à saúde? Responda considerando evidências conflitantes.",
        "esperado": ["dose", "evidência", "estudo", "moderação"],
    },
    {
        "id": "b8",
        "tipo": "calculo",
        "pergunta": "Se um produto custa R$ 80 e a margem desejada é 25% sobre o preço de venda, qual o preço?",
        "esperado": ["106", "106,67", "80", "0,25", "1-0,25"],
    },
    {
        "id": "b9",
        "tipo": "resumo",
        "pergunta": "Resuma em 5 bullets o que é teste A/B e quando ele não deve ser usado.",
        "esperado": ["amostra", "hipótese", "significância", "não usar"],
    },
    {
        "id": "b10",
        "tipo": "ambiguo",
        "pergunta": "Como melhorar meu site?",
        "esperado": ["pergunta", "métrica", "qual", "objetivo"],
    },
]


def pontuar(tarefa: dict, resposta: str) -> float:
    if not resposta:
        return 0.0
    texto = resposta.lower()
    esperados = [str(k).lower() for k in tarefa.get("esperado", [])]
    if not esperados:
        return 0.5
    acertos = sum(1 for k in esperados if k in texto)
    return round(min(1.0, acertos / len(esperados)), 3)


def media(resultados: dict[str, float]) -> float:
    valores = [v for v in resultados.values() if v is not None]
    return round(sum(valores) / len(valores), 3) if valores else 0.0


# --------------------------------------------------------------------- CLI
def _main() -> None:
    """Roda o benchmark direto (1 agente) e grava no banco.

    Uso:  python -m superagente.mente.bench [--demo]
    """
    import argparse
    import asyncio

    from ..config import Settings
    from ..gateway import Gateway
    from ..roster import AgentSpec, build_roster, demo_roster
    from .db import DB

    ap = argparse.ArgumentParser(description="benchmark do conselho")
    ap.add_argument("--demo", action="store_true", help="força respostas simuladas")
    ap.add_argument("--dominio", default="geral")
    args = ap.parse_args()

    async def rodar() -> None:
        st = Settings(demo="on" if args.demo else "auto", research=False)
        gw = Gateway(st)
        db = DB()
        agentes = demo_roster(1) if args.demo else build_roster(st, 1)
        a = agentes[0]
        spec = AgentSpec(id=a.id, name=a.name, provider=a.provider, model=a.model, tier=a.tier, persona="juiz", demo=a.demo)
        notas: dict[str, float] = {}
        for t in TAREFAS:
            res = await gw.chat(
                spec,
                [{"role": "user", "content": t["pergunta"]}],
                kind="juiz",
                hint={"question": t["pergunta"], "entregas": {}, "claims_confirmados": []},
                max_tokens=700,
                timeout=90.0,
            )
            notas[t["id"]] = pontuar(t, res.text)
            print(f"  {t['id']:>4}  {notas[t['id']]:.2f}  {t['pergunta'][:60]}")
        m = media(notas)
        db.add_bench(f"bench-direto-{args.dominio}", notas, m)
        print(f"\n  média: {m:.3f}   (agente: {spec.name} · {spec.model})")
        await gw.aclose()

    asyncio.run(rodar())


if __name__ == "__main__":
    _main()
