"""
Saídas — transformar a resposta do conselho em arquivos de verdade no seu disco.

O conselho responde em markdown. Quando a resposta traz código (um jogo em HTML,
um script, um CSS), esse código não pode morrer dentro do chat: aqui ele é
extraído, nomeado e gravado em  data/saidas/<sessão>/  para você abrir e usar.

Regras de segurança:
  • só texto (nada de executar)
  • limite de tamanho e de quantidade
  • nome de arquivo saneado (sem path traversal, sem acento)
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from .db import DATA_DIR

SAIDAS_DIR = DATA_DIR / "saidas"

EXT_POR_LINGUAGEM = {
    "html": "html",
    "htm": "html",
    "css": "css",
    "javascript": "js",
    "js": "js",
    "typescript": "ts",
    "ts": "ts",
    "python": "py",
    "py": "py",
    "json": "json",
    "svg": "svg",
    "markdown": "md",
    "md": "md",
    "bash": "sh",
    "sh": "sh",
    "sql": "sql",
    "xml": "xml",
    "yaml": "yml",
    "yml": "yml",
}

NOMES_PADRAO = {
    "html": "index.html",
    "css": "estilo.css",
    "js": "script.js",
    "ts": "script.ts",
    "py": "programa.py",
    "json": "dados.json",
    "svg": "imagem.svg",
    "md": "notas.md",
    "sh": "script.sh",
    "sql": "consultas.sql",
    "yml": "config.yml",
    "xml": "arquivo.xml",
}

MAX_ARQUIVOS = 12
MAX_BYTES = 400_000
MIN_CHARS = 60

_RE_FENCE = re.compile(r"```([A-Za-z0-9_+-]*)\n(.*?)```", re.S)
_RE_NOME = re.compile(r"([A-Za-z0-9][\w\-.]{0,60}\.(?:html|css|js|ts|py|json|md|svg|sh|sql|yml|yaml|xml|txt))", re.I)


def _slug(nome: str) -> str:
    """Nome seguro para disco: sem acento, sem caminho, sem espaço."""
    base = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    base = base.replace("\\", "/").split("/")[-1].strip()
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-._")
    return base[:80] or "arquivo.txt"


def _nome_da_vizinhanca(antes: str, linguagem: str, indice: int) -> str:
    """Procura o nome do arquivo na linha logo acima do bloco de código."""
    linhas = [l.strip(" \t*#>-|:") for l in (antes or "").splitlines() if l.strip()]
    for linha in reversed(linhas[-3:]):
        achado = _RE_NOME.search(linha)
        if achado:
            return achado.group(1)
    ext = EXT_POR_LINGUAGEM.get((linguagem or "").lower(), "txt")
    return NOMES_PADRAO.get(ext, f"arquivo-{indice}.{ext}")


def extrair_arquivos(texto: str) -> list[dict[str, Any]]:
    """Acha os blocos de código da resposta e devolve arquivos prontos para gravar."""
    if not texto:
        return []
    arquivos: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for i, m in enumerate(_RE_FENCE.finditer(texto), start=1):
        linguagem = (m.group(1) or "").strip().lower()
        corpo = (m.group(2) or "").rstrip()
        if len(corpo) < MIN_CHARS or len(corpo.encode("utf-8")) > MAX_BYTES:
            continue
        if linguagem in ("meta", "json-meta"):
            continue
        antes = texto[max(0, m.start() - 400) : m.start()]
        nome = _slug(_nome_da_vizinhanca(antes, linguagem, i))
        if nome in vistos:
            stem, _, ext = nome.rpartition(".")
            nome = _slug(f"{stem}-{i}.{ext}")
        vistos.add(nome)
        arquivos.append(
            {
                "nome": nome,
                "linguagem": linguagem or nome.rpartition(".")[2],
                "conteudo": corpo,
                "bytes": len(corpo.encode("utf-8")),
            }
        )
        if len(arquivos) >= MAX_ARQUIVOS:
            break
    return arquivos


def pasta_da_sessao(sid: str) -> Path:
    return SAIDAS_DIR / _slug(sid)


def salvar(sid: str, texto: str) -> list[dict[str, Any]]:
    """Grava no disco os arquivos da resposta final. Devolve o que foi gravado."""
    arquivos = extrair_arquivos(texto)
    if not arquivos:
        return []
    pasta = pasta_da_sessao(sid)
    pasta.mkdir(parents=True, exist_ok=True)
    gravados: list[dict[str, Any]] = []
    for a in arquivos:
        destino = pasta / a["nome"]
        try:
            destino.write_text(a["conteudo"] + "\n", encoding="utf-8")
        except OSError:
            continue
        gravados.append({**a, "caminho": str(destino), "pasta": str(pasta)})
    return gravados


def arquivos_no_disco(sid: str) -> list[dict[str, Any]]:
    pasta = pasta_da_sessao(sid)
    if not pasta.is_dir():
        return []
    saida = []
    for p in sorted(pasta.iterdir()):
        if p.is_file():
            saida.append({"nome": p.name, "caminho": str(p), "bytes": p.stat().st_size})
    return saida


def abrir(sid: str, nome: str) -> Path | None:
    """Caminho de um arquivo gravado (protegido contra sair da pasta da sessão)."""
    pasta = pasta_da_sessao(sid)
    alvo = (pasta / _slug(nome)).resolve()
    try:
        alvo.relative_to(pasta.resolve())
    except ValueError:
        return None
    return alvo if alvo.is_file() else None
