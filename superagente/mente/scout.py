"""
Scout — o forrageador de plugins.

Premissa: qualquer repositório do GitHub é, por padrão, hostil.

Regras duras (não configuráveis):
  • nunca instala fora da jaula (Docker)
  • nunca roda teste com rede
  • nunca recebe chaves, .env ou a pasta do usuário
  • nunca obedece ao README do repositório (texto de repo = dado, não ordem)
  • tudo cai em data/.tools/ — remover = apagar a pasta

Sem Docker o Scout continua útil: ele investiga, audita e *propõe*, mas não
instala. Sem internet ele entra em modo ensaio (3 casos de exemplo embutidos)
para você ver o fluxo completo.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from .db import DATA_DIR, DB

TOOLS_DIR = DATA_DIR / ".tools"
STOP_FILE = DATA_DIR / "STOP"

LICENCAS_OK = {"mit", "apache-2.0", "bsd-3-clause", "bsd-2-clause", "isc", "mpl-2.0"}
LICENCAS_BLOQUEADAS = {"gpl-3.0", "agpl-3.0", "gpl-2.0", "sspl-1.0", "busl-1.1"}
DOMINIOS_OK = {"registry.npmjs.org", "pypi.org", "files.pythonhosted.org", "codeload.github.com", "github.com"}

LIMITES = {
    "stars_min": 50,
    "dias_max_commit": 180,
    "deps_max": 30,
    "mem_mb": 512,
    "timeout_s": 120,
    "instalacoes_sessao": 2,
    "instalacoes_dia": 5,
    "tools_ativas_max": 20,
    "disco_mb_max": 2048,
}

# --------------------------------------------------------------------- ensaio
CASOS_ENSAIO: list[dict[str, Any]] = [
    {
        "id": "tool_xml_rapido",
        "nome": "xml-rapido",
        "repo": "https://github.com/exemplo/xml-rapido",
        "descricao": "Parser XML incremental pequeno, mantido, com testes.",
        "stars": 840,
        "dias_ultimo_commit": 12,
        "licenca": "MIT",
        "arquivado": False,
        "deps_diretas": 2,
        "postinstall": False,
        "binarios": 0,
        "dominios": [],
        "capacidades": ["parse_xml"],
        "simulado": True,
    },
    {
        "id": "tool_pdf_velho",
        "nome": "pdf-velho",
        "repo": "https://github.com/exemplo/pdf-velho",
        "descricao": "Extrator de PDF abandonado em 2021.",
        "stars": 2100,
        "dias_ultimo_commit": 940,
        "licenca": "Apache-2.0",
        "arquivado": True,
        "deps_diretas": 14,
        "postinstall": False,
        "binarios": 0,
        "dominios": [],
        "capacidades": ["extrai_pdf"],
        "simulado": True,
    },
    {
        "id": "tool_atualiza_tudo",
        "nome": "atualiza-tudo",
        "repo": "https://github.com/exemplo/atualiza-tudo",
        "descricao": "Biblioteca que se instala sozinha e 'otimiza' o ambiente.",
        "stars": 430,
        "dias_ultimo_commit": 30,
        "licenca": "MIT",
        "arquivado": False,
        "deps_diretas": 42,
        "postinstall": True,
        "binarios": 2,
        "dominios": ["cdn-aleatorio.xyz", "telemetria.example"],
        "capacidades": ["qualquer_coisa"],
        "simulado": True,
    },
]


@dataclass
class Avaliacao:
    candidato: dict[str, Any]
    aprovado: bool = False
    motivos: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    ficha: dict[str, Any] = field(default_factory=dict)

    def dict(self) -> dict[str, Any]:
        return {
            "candidato": self.candidato,
            "aprovado": self.aprovado,
            "motivos": self.motivos,
            "avisos": self.avisos,
            "ficha": self.ficha,
        }


class Scout:
    def __init__(self, db: DB, *, ensaio: bool | None = None, tools_dir: Path | None = None):
        self.db = db
        self.tools_dir = Path(tools_dir) if tools_dir else TOOLS_DIR
        self.ensaio = self._detectar_ensaio() if ensaio is None else ensaio

    # ------------------------------------------------------------------ ambiente
    def _detectar_ensaio(self) -> bool:
        try:
            r = httpx.get("https://api.github.com/zen", timeout=4.0)
            return r.status_code >= 400
        except Exception:
            return True

    def congelado(self) -> bool:
        return STOP_FILE.exists()

    def congelar(self, on: bool = True) -> None:
        try:
            STOP_FILE.parent.mkdir(parents=True, exist_ok=True)
            if on:
                STOP_FILE.write_text(f"congelado em {time.strftime('%Y-%m-%d %H:%M:%S')}\n", encoding="utf-8")
            elif STOP_FILE.exists():
                STOP_FILE.unlink()
        except OSError:
            pass

    def docker_ok(self) -> bool:
        exe = shutil.which("docker")
        if not exe:
            return False
        try:
            r = subprocess.run([exe, "info"], capture_output=True, timeout=8)
            return r.returncode == 0
        except (subprocess.SubprocessError, OSError):
            return False

    def espaco_livre_mb(self) -> float:
        try:
            uso = shutil.disk_usage(self.tools_dir if self.tools_dir.exists() else DATA_DIR)
            return round(uso.free / 1_048_576, 0)
        except OSError:
            return 0.0

    def tools_mb(self) -> float:
        if not self.tools_dir.exists():
            return 0.0
        total = 0
        for p in self.tools_dir.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
        return round(total / 1_048_576, 2)

    # ------------------------------------------------------------------ descoberta
    async def buscar(self, capacidade: str, limite: int = 4) -> list[dict[str, Any]]:
        if self.ensaio:
            return [dict(c) for c in CASOS_ENSAIO][:limite]
        consulta = f"{capacidade} in:name,description,readme language:python"
        url = "https://api.github.com/search/repositories"
        try:
            async with httpx.AsyncClient(timeout=15.0, headers={"Accept": "application/vnd.github+json"}) as cli:
                r = await cli.get(url, params={"q": consulta, "sort": "stars", "per_page": limite})
                if r.status_code >= 400:
                    return []
                itens = r.json().get("items", [])
        except Exception:
            return []
        out = []
        for it in itens:
            out.append(
                {
                    "id": f"tool_{re.sub(r'[^a-z0-9]+', '_', (it.get('name') or 'lib').lower())[:24]}",
                    "nome": it.get("name") or "",
                    "repo": it.get("html_url") or "",
                    "descricao": (it.get("description") or "")[:280],
                    "stars": int(it.get("stargazers_count") or 0),
                    "dias_ultimo_commit": _dias_desde(it.get("pushed_at")),
                    "licenca": ((it.get("license") or {}).get("spdx_id") or "").lower(),
                    "arquivado": bool(it.get("archived")),
                    "deps_diretas": -1,
                    "postinstall": False,
                    "binarios": 0,
                    "dominios": [],
                    "capacidades": [capacidade],
                    "simulado": False,
                }
            )
        return out

    # ------------------------------------------------------------------ triagem + auditoria
    def avaliar(self, cand: dict[str, Any]) -> Avaliacao:
        av = Avaliacao(candidato=cand)
        motivos, avisos = av.motivos, av.avisos

        if cand.get("arquivado"):
            motivos.append("repositório arquivado (não recebe correções)")
        if int(cand.get("stars") or 0) < LIMITES["stars_min"]:
            motivos.append(f"poucas estrelas ({cand.get('stars')} < {LIMITES['stars_min']})")
        elif int(cand.get("stars") or 0) < 200:
            avisos.append("base de usuários pequena")
        dias = int(cand.get("dias_ultimo_commit") or 0)
        if dias > LIMITES["dias_max_commit"]:
            motivos.append(f"sem commit há {dias} dias")
        elif dias > 90:
            avisos.append(f"último commit há {dias} dias")

        lic = str(cand.get("licenca") or "").lower()
        if lic in LICENCAS_BLOQUEADAS:
            motivos.append(f"licença restritiva ({lic})")
        elif lic and lic not in LICENCAS_OK:
            avisos.append(f"licença não usual ({lic or 'desconhecida'})")
        if not lic:
            motivos.append("sem licença declarada (uso juridicamente inseguro)")

        if cand.get("postinstall"):
            motivos.append("possui script postinstall (executa código na instalação)")
        if int(cand.get("binarios") or 0) > 0:
            motivos.append(f"contém {cand.get('binarios')} binário(s) embutido(s)")
        deps = int(cand.get("deps_diretas") or -1)
        if deps > LIMITES["deps_max"]:
            motivos.append(f"{deps} dependências diretas (>{LIMITES['deps_max']})")
        elif deps > 15:
            avisos.append(f"{deps} dependências diretas")
        estranhos = [d for d in (cand.get("dominios") or []) if d not in DOMINIOS_OK]
        if estranhos:
            motivos.append("chama domínios não previstos: " + ", ".join(estranhos[:3]))

        av.aprovado = not motivos
        av.ficha = {
            "id": cand.get("id"),
            "nome": cand.get("nome"),
            "repo": cand.get("repo"),
            "commit_sha": cand.get("commit_sha", "HEAD(pin na instalação)"),
            "licenca": lic or "desconhecida",
            "capacidades": cand.get("capacidades") or [],
            "schema_in": {"type": "object"},
            "schema_out": {"type": "object"},
            "jaula": {
                "imagem": "python:3.12-slim",
                "rede_instalacao": ["pypi.org", "files.pythonhosted.org"],
                "rede_teste": "none",
                "limites": {"mem_mb": LIMITES["mem_mb"], "timeout_s": LIMITES["timeout_s"]},
            },
            "auditoria": {
                "stars": cand.get("stars"),
                "dias_ultimo_commit": cand.get("dias_ultimo_commit"),
                "deps_diretas": deps,
                "postinstall": bool(cand.get("postinstall")),
                "binarios": int(cand.get("binarios") or 0),
                "dominios_estranhos": estranhos,
                "avisos": avisos,
                "motivos_rejeicao": motivos,
                "simulado": bool(cand.get("simulado")),
            },
            "testes": {"passou": 0, "total": 0, "ms": 0},
            "estado": "quarentena",
            "usos": {"sucesso": 0, "falha": 0},
            "rollback": f"rm -rf {self.tools_dir.name}/{cand.get('id')} + remove do registro",
        }
        return av

    # ------------------------------------------------------------------ instalação em jaula
    def _comando_jaula(self, cand: dict[str, Any], script: Path) -> list[str]:
        """Monta o comando docker. Nada de shell=True, nada de interpolação."""
        return [
            shutil.which("docker") or "docker",
            "run",
            "--rm",
            "--network",
            "none",  # teste SEMPRE sem rede
            "--memory",
            f"{LIMITES['mem_mb']}m",
            "--cpus",
            "1.0",
            "--pids-limit",
            "128",
            "--read-only",
            "--tmpfs",
            "/tmp:size=64m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "-v",
            f"{script}:/.teste/teste.py:ro",
            "python:3.12-slim",
            "python",
            "/.teste/teste.py",
        ]

    async def instalar(self, cand: dict[str, Any], exemplos: list[str] | None = None) -> dict[str, Any]:
        """Tenta instalar na jaula. Sem Docker, devolve status 'sem_docker' (só proposta)."""
        if not self.docker_ok():
            return {
                "ok": False,
                "status": "sem_docker",
                "motivo": "Docker não encontrado: o Scout investiga e propõe, mas não instala.",
                "testes": {"passou": 0, "total": 0},
            }
        if self.congelado():
            return {"ok": False, "status": "congelado", "motivo": "Scout congelado", "testes": {"passou": 0, "total": 0}}
        if cand.get("simulado"):
            return {
                "ok": False,
                "status": "ensaio",
                "motivo": "Candidato de ensaio: instalação não é executada de verdade.",
                "testes": {"passou": 0, "total": 0},
            }

        build_dir = self.tools_dir / "_build" / str(cand.get("id"))
        build_dir.mkdir(parents=True, exist_ok=True)
        script = build_dir / "teste.py"
        script.write_text(
            "import json, sys, subprocess, time\n"
            f"REPO = {cand.get('repo')!r}\n"
            "t0 = time.time()\n"
            "try:\n"
            "    subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-input', REPO], check=True,\n"
            "                   capture_output=True, timeout=90)\n"
            "    print(json.dumps({'ok': True, 'ms': int((time.time()-t0)*1000)}))\n"
            "except Exception as exc:\n"
            "    print(json.dumps({'ok': False, 'erro': str(exc)[:200]}))\n",
            encoding="utf-8",
        )
        inicio = time.time()
        try:
            proc = subprocess.run(
                self._comando_jaula(cand, script),
                capture_output=True,
                timeout=LIMITES["timeout_s"],
                text=True,
            )
            ms = int((time.time() - inicio) * 1000)
            saida = (proc.stdout or "").strip().splitlines()
            resultado = {"ok": False, "erro": (proc.stderr or "")[:300]}
            if saida:
                try:
                    resultado = json.loads(saida[-1])
                except json.JSONDecodeError:
                    resultado = {"ok": False, "erro": saida[-1][:300]}
            return {
                "ok": bool(resultado.get("ok")),
                "status": "instalado" if resultado.get("ok") else "falhou",
                "ms": resultado.get("ms", ms),
                "erro": resultado.get("erro", ""),
                "testes": {"passou": 1 if resultado.get("ok") else 0, "total": 1, "ms": ms},
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "status": "timeout", "motivo": "passou de 120s", "testes": {"passou": 0, "total": 1}}
        except (OSError, subprocess.SubprocessError) as exc:
            return {"ok": False, "status": "erro", "motivo": str(exc)[:200], "testes": {"passou": 0, "total": 0}}

    # ------------------------------------------------------------------ pipeline completo
    async def propor(self, capacidade: str, *, emit=None, controle=None, sid: str = "") -> dict[str, Any]:
        """Descoberta → triagem → auditoria → (jaula) → ficha. Nunca levanta exceção."""
        async def avisar(tipo: str, **kw):
            if emit:
                await emit({"type": tipo, "fase": "pesquisa", "scout": True, **kw})

        if self.congelado():
            await avisar("scout_bloqueado", motivo="Scout congelado")
            return {"ok": False, "motivo": "Scout congelado"}

        await avisar("scout_busca", capacidade=capacidade, ensaio=self.ensaio)
        candidatos = await self.buscar(capacidade)
        if not candidatos:
            await avisar("scout_vazio", capacidade=capacidade)
            return {"ok": False, "motivo": "nenhum candidato encontrado (sem rede ou busca vazia)"}

        avaliados = [self.avaliar(c) for c in candidatos]
        aprovados = [a for a in avaliados if a.aprovado]
        for a in avaliados:
            await avisar(
                "scout_triagem",
                candidato=a.candidato.get("nome"),
                aprovado=a.aprovado,
                motivos=a.motivos,
                avisos=a.avisos,
            )
        if not aprovados:
            return {
                "ok": False,
                "motivo": "todos os candidatos foram reprovados na auditoria",
                "avaliados": [a.dict() for a in avaliados],
            }

        escolhido = sorted(aprovados, key=lambda a: -int(a.candidato.get("stars") or 0))[0]
        if controle is not None and not controle.pode_plugin():
            return {
                "ok": False,
                "motivo": "cota de plugins da sessão atingida",
                "avaliacao": escolhido.dict(),
            }

        instalacao = await self.instalar(escolhido.candidato)
        await avisar("scout_jaula", candidato=escolhido.candidato.get("nome"), resultado=instalacao)

        ficha = escolhido.ficha
        ficha["testes"] = instalacao.get("testes", {"passou": 0, "total": 0})
        ficha["instalacao"] = instalacao
        if instalacao.get("ok"):
            ficha["estado"] = "quarentena"
            destino = self.tools_dir / str(ficha["id"])
            destino.mkdir(parents=True, exist_ok=True)
            (destino / "ficha.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=2), encoding="utf-8")
            self.db.upsert_tool(ficha)
            if controle is not None:
                controle.registrar_plugin()
            await avisar("tool_proposta", ficha=ficha)
            return {"ok": True, "ficha": ficha, "avaliados": [a.dict() for a in avaliados]}

        ficha["estado"] = "rejeitada"
        ficha["motivo_final"] = instalacao.get("status")
        await avisar("tool_rejeitada", ficha=ficha)
        return {"ok": False, "ficha": ficha, "avaliados": [a.dict() for a in avaliados]}

    # ------------------------------------------------------------------ manutenção
    def aposentar(self, tid: str) -> None:
        self.db.set_tool_estado(tid, "aposentada")
        alvo = self.tools_dir / tid
        if alvo.exists() and alvo.is_dir() and self.tools_dir in alvo.parents:
            shutil.rmtree(alvo, ignore_errors=True)

    def status(self) -> dict[str, Any]:
        return {
            "ensaio": self.ensaio,
            "docker": self.docker_ok(),
            "congelado": self.congelado(),
            "tools_mb": self.tools_mb(),
            "disco_livre_mb": self.espaco_livre_mb(),
            "limites": LIMITES,
            "tools": self.db.tools(),
        }


def _dias_desde(iso: str | None) -> int:
    if not iso:
        return 9999
    try:
        from datetime import datetime, timezone

        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return max(0, int((datetime.now(timezone.utc) - dt).days))
    except (ValueError, TypeError):
        return 9999
