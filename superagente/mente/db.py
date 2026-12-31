"""
Mnemos — o banco de dados do conselho.

Um único SQLite (WAL) com tudo: sessões, claims, fontes, artefatos, conflitos,
mensagens, tarefas, becos, ferramentas, reputação, memória de longo prazo e o
log de eventos (append-only, que é a fonte da verdade para replay/retomada).

Sessões são "temporárias": ao expirar o TTL, todas as linhas daquela sessão são
apagadas, mas o snapshot (md + jsonl) fica no disco.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

DATA_DIR = Path(os.getenv("SA_DATA_DIR") or (Path(__file__).resolve().parent.parent.parent / "data"))
SCHEMA_VERSION = 1

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS meta (chave TEXT PRIMARY KEY, valor TEXT);

-- ---------------------------------------------------------------- sessões
CREATE TABLE IF NOT EXISTS sessions (
  id            TEXT PRIMARY KEY,
  pergunta      TEXT NOT NULL,
  dominio       TEXT NOT NULL DEFAULT 'geral',
  opts          TEXT NOT NULL DEFAULT '{}',
  estado        TEXT NOT NULL DEFAULT 'fila',
  fase          TEXT NOT NULL DEFAULT '',
  checkpoint    TEXT NOT NULL DEFAULT '{}',
  orcamento     TEXT NOT NULL DEFAULT '{}',
  consumo       TEXT NOT NULL DEFAULT '{}',
  demo          INTEGER NOT NULL DEFAULT 0,
  erro          TEXT NOT NULL DEFAULT '',
  final         TEXT NOT NULL DEFAULT '',
  meta_json     TEXT NOT NULL DEFAULT '{}',
  criado_em     REAL NOT NULL,
  iniciado_em   REAL,
  encerrado_em  REAL,
  expira_em     REAL
);

-- ---------------------------------------------------------------- agentes do elenco
CREATE TABLE IF NOT EXISTS agentes (
  sessao     TEXT NOT NULL,
  id         TEXT NOT NULL,
  nome       TEXT NOT NULL,
  papel      TEXT NOT NULL,
  provedor   TEXT NOT NULL,
  modelo     TEXT NOT NULL,
  tier       INTEGER NOT NULL DEFAULT 2,
  demo       INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (sessao, id)
);

-- ---------------------------------------------------------------- fontes
CREATE TABLE IF NOT EXISTS sources (
  id          TEXT PRIMARY KEY,
  sessao      TEXT NOT NULL,
  url         TEXT NOT NULL,
  titulo      TEXT NOT NULL DEFAULT '',
  trecho      TEXT NOT NULL DEFAULT '',
  confiab     INTEGER NOT NULL DEFAULT 50,
  origem      TEXT NOT NULL DEFAULT 'web',
  criado_em   REAL NOT NULL
);

-- ---------------------------------------------------------------- claims
CREATE TABLE IF NOT EXISTS claims (
  id          TEXT PRIMARY KEY,
  sessao      TEXT NOT NULL,
  hash        TEXT NOT NULL,
  texto       TEXT NOT NULL,
  confianca   TEXT NOT NULL DEFAULT 'media',
  status      TEXT NOT NULL DEFAULT 'proposta',
  fonte       TEXT NOT NULL DEFAULT '',
  autor       TEXT NOT NULL,
  dominio     TEXT NOT NULL DEFAULT 'geral',
  tainted     INTEGER NOT NULL DEFAULT 0,
  criado_em   REAL NOT NULL,
  atualizado  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_claims_sessao ON claims(sessao, status);

-- ---------------------------------------------------------------- conflitos
CREATE TABLE IF NOT EXISTS conflicts (
  id          TEXT PRIMARY KEY,
  sessao      TEXT NOT NULL,
  claim_a     TEXT NOT NULL,
  claim_b     TEXT NOT NULL,
  status      TEXT NOT NULL DEFAULT 'aberto',
  veredito    TEXT NOT NULL DEFAULT '',
  justificativa TEXT NOT NULL DEFAULT '',
  juiz        TEXT NOT NULL DEFAULT '',
  criado_em   REAL NOT NULL,
  fechado_em  REAL
);

-- ---------------------------------------------------------------- artefatos
CREATE TABLE IF NOT EXISTS artifacts (
  id          TEXT PRIMARY KEY,
  sessao      TEXT NOT NULL,
  tipo        TEXT NOT NULL DEFAULT 'markdown',
  titulo      TEXT NOT NULL DEFAULT '',
  etapa       TEXT NOT NULL DEFAULT '',
  autor       TEXT NOT NULL DEFAULT '',
  versao      INTEGER NOT NULL DEFAULT 1,
  criado_em   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS artifact_versions (
  artifact_id TEXT NOT NULL,
  versao      INTEGER NOT NULL,
  conteudo    TEXT NOT NULL,
  hash        TEXT NOT NULL,
  motivo      TEXT NOT NULL DEFAULT '',
  autor       TEXT NOT NULL DEFAULT '',
  criado_em   REAL NOT NULL,
  PRIMARY KEY (artifact_id, versao)
);

-- ---------------------------------------------------------------- tarefas
CREATE TABLE IF NOT EXISTS tasks (
  id          TEXT PRIMARY KEY,
  sessao      TEXT NOT NULL,
  titulo      TEXT NOT NULL,
  brief       TEXT NOT NULL DEFAULT '',
  dono        TEXT NOT NULL DEFAULT '',
  status      TEXT NOT NULL DEFAULT 'aberta',
  depende     TEXT NOT NULL DEFAULT '[]',
  ordem       INTEGER NOT NULL DEFAULT 0,
  criado_em   REAL NOT NULL,
  fechado_em  REAL
);

-- ---------------------------------------------------------------- mensagens (correio)
CREATE TABLE IF NOT EXISTS messages (
  id          TEXT PRIMARY KEY,
  sessao      TEXT NOT NULL,
  sala        TEXT NOT NULL DEFAULT 'geral',
  de          TEXT NOT NULL,
  para        TEXT NOT NULL,
  tipo        TEXT NOT NULL,
  assunto     TEXT NOT NULL DEFAULT '',
  corpo       TEXT NOT NULL DEFAULT '',
  refs        TEXT NOT NULL DEFAULT '{}',
  resposta_a  TEXT NOT NULL DEFAULT '',
  ts          REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_msg_sessao ON messages(sessao, ts);

-- ---------------------------------------------------------------- becos
CREATE TABLE IF NOT EXISTS dead_ends (
  id          TEXT PRIMARY KEY,
  sessao      TEXT NOT NULL,
  tema        TEXT NOT NULL,
  tentativa   TEXT NOT NULL,
  por_que     TEXT NOT NULL,
  autor       TEXT NOT NULL,
  ts          REAL NOT NULL
);

-- ---------------------------------------------------------------- ferramentas (Scout)
CREATE TABLE IF NOT EXISTS tools (
  id            TEXT PRIMARY KEY,
  nome          TEXT NOT NULL,
  repo          TEXT NOT NULL DEFAULT '',
  commit_sha    TEXT NOT NULL DEFAULT '',
  licenca       TEXT NOT NULL DEFAULT '',
  capacidades   TEXT NOT NULL DEFAULT '[]',
  ficha         TEXT NOT NULL DEFAULT '{}',
  estado        TEXT NOT NULL DEFAULT 'quarentena',
  testes_ok     INTEGER NOT NULL DEFAULT 0,
  testes_total  INTEGER NOT NULL DEFAULT 0,
  usos_ok       INTEGER NOT NULL DEFAULT 0,
  usos_falha    INTEGER NOT NULL DEFAULT 0,
  criado_em     REAL NOT NULL,
  atualizado    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tool_uses (
  id        TEXT PRIMARY KEY,
  tool_id   TEXT NOT NULL,
  agente    TEXT NOT NULL DEFAULT '',
  ok        INTEGER NOT NULL DEFAULT 1,
  ms        INTEGER NOT NULL DEFAULT 0,
  erro      TEXT NOT NULL DEFAULT '',
  ts        REAL NOT NULL
);

-- ---------------------------------------------------------------- reputação
CREATE TABLE IF NOT EXISTS reputation (
  agente      TEXT NOT NULL,
  dominio     TEXT NOT NULL,
  tarefas     INTEGER NOT NULL DEFAULT 0,
  acertos     INTEGER NOT NULL DEFAULT 0,
  brier_soma  REAL NOT NULL DEFAULT 0,
  brier_n     INTEGER NOT NULL DEFAULT 0,
  tokens      INTEGER NOT NULL DEFAULT 0,
  atualizado  REAL NOT NULL,
  PRIMARY KEY (agente, dominio)
);

-- ---------------------------------------------------------------- memória de longo prazo
CREATE TABLE IF NOT EXISTS memory (
  id          TEXT PRIMARY KEY,
  tipo        TEXT NOT NULL,
  texto       TEXT NOT NULL,
  dominio     TEXT NOT NULL DEFAULT 'geral',
  confianca   TEXT NOT NULL DEFAULT 'media',
  estado      TEXT NOT NULL DEFAULT 'provisoria',
  evidencia   TEXT NOT NULL DEFAULT '{}',
  hash        TEXT NOT NULL DEFAULT '',
  tainted     INTEGER NOT NULL DEFAULT 0,
  usos        INTEGER NOT NULL DEFAULT 0,
  acertos     INTEGER NOT NULL DEFAULT 0,
  criado_em   REAL NOT NULL,
  revisar_em  REAL,
  revogada_por TEXT NOT NULL DEFAULT ''
);

-- ---------------------------------------------------------------- eventos (fonte da verdade)
CREATE TABLE IF NOT EXISTS events (
  seq     INTEGER PRIMARY KEY AUTOINCREMENT,
  sessao  TEXT NOT NULL,
  tipo    TEXT NOT NULL,
  payload TEXT NOT NULL DEFAULT '{}',
  ts      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_sessao ON events(sessao, seq);

-- ---------------------------------------------------------------- benchmark
CREATE TABLE IF NOT EXISTS bench_runs (
  id        TEXT PRIMARY KEY,
  rotulo    TEXT NOT NULL DEFAULT '',
  resultado TEXT NOT NULL DEFAULT '{}',
  media     REAL NOT NULL DEFAULT 0,
  ts        REAL NOT NULL
);
"""


def _uid(prefix: str) -> str:
    return f"{prefix}_{os.urandom(5).hex()}"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def text_hash(text: str) -> str:
    return hashlib.sha1(_norm(text).encode("utf-8")).hexdigest()[:16]


class DB:
    """Acesso ao SQLite. Uma conexão por thread (WAL aguenta bem)."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else DATA_DIR / "superagente.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self.init()

    # ------------------------------------------------------------------ conexão
    @property
    def conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=15, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
        return conn

    def init(self) -> None:
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self.conn.execute("INSERT OR IGNORE INTO meta (chave, valor) VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
        self.conn.commit()

    def q(self, sql: str, args: Iterable = ()) -> list[sqlite3.Row]:
        return list(self.conn.execute(sql, tuple(args)))

    def one(self, sql: str, args: Iterable = ()) -> sqlite3.Row | None:
        cur = self.conn.execute(sql, tuple(args))
        return cur.fetchone()

    def x(self, sql: str, args: Iterable = ()) -> None:
        self.conn.execute(sql, tuple(args))
        self.conn.commit()

    def execmany(self, sql: str, rows: Iterable[Iterable]) -> None:
        self.conn.executemany(sql, rows)
        self.conn.commit()

    # ------------------------------------------------------------------ sessões
    def criar_sessao(self, pergunta: str, dominio: str, opts: dict, orcamento: dict, demo: bool, ttl_dias: int = 7) -> dict:
        sid = _uid("s")
        now = time.time()
        self.x(
            """INSERT INTO sessions (id, pergunta, dominio, opts, estado, orcamento, consumo, demo, criado_em, expira_em)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                sid,
                pergunta,
                dominio,
                json.dumps(opts, ensure_ascii=False),
                "fila",
                json.dumps(orcamento),
                json.dumps({"tokens": 0, "chamadas": 0, "segundos": 0, "plugins": 0}),
                1 if demo else 0,
                now,
                now + ttl_dias * 86400,
            ),
        )
        return self.get_sessao(sid)

    def get_sessao(self, sid: str) -> dict | None:
        row = self.one("SELECT * FROM sessions WHERE id=?", (sid,))
        return self._sessao_dict(row) if row else None

    def _sessao_dict(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        for k in ("opts", "checkpoint", "orcamento", "consumo", "meta_json"):
            try:
                d[k] = json.loads(d.get(k) or "{}")
            except Exception:
                d[k] = {}
        d["demo"] = bool(d.get("demo"))
        return d

    def set_sessao(self, sid: str, **campos) -> None:
        if not campos:
            return
        for k in ("opts", "checkpoint", "orcamento", "consumo", "meta_json"):
            if k in campos and not isinstance(campos[k], str):
                campos[k] = json.dumps(campos[k], ensure_ascii=False)
        cols = ", ".join(f"{k}=?" for k in campos)
        self.x(f"UPDATE sessions SET {cols} WHERE id=?", (*campos.values(), sid))

    def listar_sessoes(self, limite: int = 40) -> list[dict]:
        rows = self.q("SELECT * FROM sessions ORDER BY criado_em DESC LIMIT ?", (limite,))
        return [self._sessao_dict(r) for r in rows]

    def sessoes_abertas(self) -> list[dict]:
        rows = self.q(
            "SELECT * FROM sessions WHERE estado NOT IN ('concluida','falhou','abortada') ORDER BY criado_em"
        )
        return [self._sessao_dict(r) for r in rows]

    def agentes(self, sid: str) -> list[dict]:
        return [dict(r) for r in self.q("SELECT * FROM agentes WHERE sessao=?", (sid,))]

    def add_agente(self, sid: str, a: dict) -> None:
        self.x(
            "INSERT OR REPLACE INTO agentes (sessao,id,nome,papel,provedor,modelo,tier,demo) VALUES (?,?,?,?,?,?,?,?)",
            (sid, a["id"], a["nome"], a["papel"], a["provedor"], a["modelo"], a.get("tier", 2), 1 if a.get("demo") else 0),
        )

    # ------------------------------------------------------------------ fontes
    def add_source(self, sid: str, url: str, titulo: str, trecho: str, confiab: int = 50, origem: str = "web") -> str:
        existente = self.one("SELECT id FROM sources WHERE sessao=? AND url=?", (sid, url))
        if existente:
            return existente["id"]
        sid_src = _uid("s")
        self.x(
            "INSERT INTO sources (id,sessao,url,titulo,trecho,confiab,origem,criado_em) VALUES (?,?,?,?,?,?,?,?)",
            (sid_src, sid, url, titulo[:300], trecho[:4000], confiab, origem, time.time()),
        )
        return sid_src

    def sources(self, sid: str) -> list[dict]:
        return [dict(r) for r in self.q("SELECT * FROM sources WHERE sessao=? ORDER BY criado_em", (sid,))]

    # ------------------------------------------------------------------ claims
    def add_claim(
        self,
        sid: str,
        texto: str,
        autor: str,
        confianca: str = "media",
        fonte: str = "",
        dominio: str = "geral",
        tainted: bool = False,
        status: str = "proposta",
    ) -> str | None:
        h = text_hash(texto)
        if self.one("SELECT id FROM claims WHERE sessao=? AND hash=?", (sid, h)):
            return None
        cid = _uid("c")
        now = time.time()
        self.x(
            """INSERT INTO claims (id,sessao,hash,texto,confianca,status,fonte,autor,dominio,tainted,criado_em,atualizado)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (cid, sid, h, texto[:1000], confianca, status, fonte, autor, dominio, 1 if tainted else 0, now, now),
        )
        return cid

    def set_claim_status(self, cid: str, status: str) -> None:
        self.x("UPDATE claims SET status=?, atualizado=? WHERE id=?", (status, time.time(), cid))

    def claims(self, sid: str, status: str | None = None, limite: int = 200) -> list[dict]:
        if status:
            rows = self.q(
                "SELECT * FROM claims WHERE sessao=? AND status=? ORDER BY criado_em DESC LIMIT ?", (sid, status, limite)
            )
        else:
            rows = self.q("SELECT * FROM claims WHERE sessao=? ORDER BY criado_em DESC LIMIT ?", (sid, limite))
        return [dict(r) for r in rows]

    def claims_confirmados(self, sid: str, dominio: str | None = None, limite: int = 30) -> list[dict]:
        if dominio:
            rows = self.q(
                "SELECT * FROM claims WHERE sessao=? AND status='confirmada' AND dominio=? ORDER BY criado_em DESC LIMIT ?",
                (sid, dominio, limite),
            )
        else:
            rows = self.q(
                "SELECT * FROM claims WHERE sessao=? AND status='confirmada' ORDER BY criado_em DESC LIMIT ?",
                (sid, limite),
            )
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ conflitos
    def add_conflict(self, sid: str, ca: str, cb: str) -> str:
        cid = _uid("k")
        self.x(
            "INSERT INTO conflicts (id,sessao,claim_a,claim_b,status,criado_em) VALUES (?,?,?,?,?,?)",
            (cid, sid, ca, cb, "aberto", time.time()),
        )
        for c in (ca, cb):
            self.x("UPDATE claims SET status='contradita', atualizado=? WHERE id=?", (time.time(), c))
        return cid

    def conflitos(self, sid: str, status: str | None = None) -> list[dict]:
        if status:
            rows = self.q("SELECT * FROM conflicts WHERE sessao=? AND status=? ORDER BY criado_em", (sid, status))
        else:
            rows = self.q("SELECT * FROM conflicts WHERE sessao=? ORDER BY criado_em", (sid,))
        return [dict(r) for r in rows]

    def fechar_conflito(self, cid: str, veredito: str, justificativa: str, juiz: str, vencedor: str | None, perdedor: str | None) -> None:
        self.x(
            "UPDATE conflicts SET status='fechado', veredito=?, justificativa=?, juiz=?, fechado_em=? WHERE id=?",
            (veredito, justificativa[:2000], juiz, time.time(), cid),
        )
        if vencedor:
            self.set_claim_status(vencedor, "confirmada")
        if perdedor:
            self.set_claim_status(perdedor, "refutada")

    # ------------------------------------------------------------------ artefatos
    def add_artifact(self, sid: str, titulo: str, conteudo: str, autor: str, etapa: str = "", tipo: str = "markdown") -> str:
        aid = _uid("art")
        now = time.time()
        self.x(
            "INSERT INTO artifacts (id,sessao,tipo,titulo,etapa,autor,versao,criado_em) VALUES (?,?,?,?,?,?,?,?)",
            (aid, sid, tipo, titulo[:200], etapa, autor, 1, now),
        )
        self.x(
            "INSERT INTO artifact_versions (artifact_id,versao,conteudo,hash,motivo,autor,criado_em) VALUES (?,?,?,?,?,?,?)",
            (aid, 1, conteudo, text_hash(conteudo), "criação", autor, now),
        )
        return aid

    def nova_versao(self, aid: str, conteudo: str, autor: str, motivo: str = "") -> int:
        row = self.one("SELECT MAX(versao) AS v FROM artifact_versions WHERE artifact_id=?", (aid,))
        v = int(row["v"] or 0) + 1
        self.x(
            "INSERT INTO artifact_versions (artifact_id,versao,conteudo,hash,motivo,autor,criado_em) VALUES (?,?,?,?,?,?,?)",
            (aid, v, conteudo, text_hash(conteudo), motivo[:300], autor, time.time()),
        )
        self.x("UPDATE artifacts SET versao=? WHERE id=?", (v, aid))
        return v

    def artefatos(self, sid: str, etapa: str | None = None) -> list[dict]:
        if etapa:
            rows = self.q("SELECT * FROM artifacts WHERE sessao=? AND etapa=? ORDER BY criado_em", (sid, etapa))
        else:
            rows = self.q("SELECT * FROM artifacts WHERE sessao=? ORDER BY criado_em", (sid,))
        return [dict(r) for r in rows]

    def conteudo_artefato(self, aid: str, versao: int | None = None) -> str:
        if versao is None:
            row = self.one("SELECT conteudo FROM artifact_versions WHERE artifact_id=? ORDER BY versao DESC LIMIT 1", (aid,))
        else:
            row = self.one("SELECT conteudo FROM artifact_versions WHERE artifact_id=? AND versao=?", (aid, versao))
        return row["conteudo"] if row else ""

    # ------------------------------------------------------------------ tarefas
    def add_task(self, sid: str, titulo: str, brief: str, dono: str, depende: list[str] | None = None, ordem: int = 0) -> str:
        tid = _uid("t")
        self.x(
            "INSERT INTO tasks (id,sessao,titulo,brief,dono,status,depende,ordem,criado_em) VALUES (?,?,?,?,?,?,?,?,?)",
            (tid, sid, titulo[:200], brief[:600], dono, "aberta", json.dumps(depende or []), ordem, time.time()),
        )
        return tid

    def tasks(self, sid: str) -> list[dict]:
        rows = self.q("SELECT * FROM tasks WHERE sessao=? ORDER BY ordem", (sid,))
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["depende"] = json.loads(d.get("depende") or "[]")
            except Exception:
                d["depende"] = []
            out.append(d)
        return out

    def fechar_task(self, tid: str, status: str = "feita") -> None:
        self.x("UPDATE tasks SET status=?, fechado_em=? WHERE id=?", (status, time.time(), tid))

    # ------------------------------------------------------------------ mensagens
    def add_message(
        self,
        sid: str,
        de: str,
        para: str,
        tipo: str,
        assunto: str = "",
        corpo: str = "",
        refs: dict | None = None,
        resposta_a: str = "",
        sala: str = "geral",
    ) -> str:
        mid = _uid("m")
        self.x(
            """INSERT INTO messages (id,sessao,sala,de,para,tipo,assunto,corpo,refs,resposta_a,ts)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (mid, sid, sala, de, para, tipo, assunto[:200], corpo[:4000], json.dumps(refs or {}), resposta_a, time.time()),
        )
        return mid

    def messages(self, sid: str, limite: int = 200) -> list[dict]:
        rows = self.q("SELECT * FROM messages WHERE sessao=? ORDER BY ts LIMIT ?", (sid, limite))
        return [dict(r) for r in rows]

    def contar_mensagens(self, sid: str, agente: str, sala: str) -> int:
        row = self.one("SELECT COUNT(*) AS n FROM messages WHERE sessao=? AND de=? AND sala=?", (sid, agente, sala))
        return int(row["n"] if row else 0)

    # ------------------------------------------------------------------ becos
    def add_beco(self, sid: str, tema: str, tentativa: str, por_que: str, autor: str) -> str:
        bid = _uid("d")
        self.x(
            "INSERT INTO dead_ends (id,sessao,tema,tentativa,por_que,autor,ts) VALUES (?,?,?,?,?,?,?)",
            (bid, sid, tema[:200], tentativa[:600], por_que[:600], autor, time.time()),
        )
        return bid

    def becos(self, sid: str) -> list[dict]:
        return [dict(r) for r in self.q("SELECT * FROM dead_ends WHERE sessao=? ORDER BY ts", (sid,))]

    # ------------------------------------------------------------------ ferramentas
    def upsert_tool(self, ficha: dict) -> str:
        tid = ficha["id"]
        now = time.time()
        existente = self.one("SELECT id FROM tools WHERE id=?", (tid,))
        valores = (
            ficha.get("nome", tid),
            ficha.get("repo", ""),
            ficha.get("commit_sha", ""),
            ficha.get("licenca", ""),
            json.dumps(ficha.get("capacidades", []), ensure_ascii=False),
            json.dumps(ficha, ensure_ascii=False),
            ficha.get("estado", "quarentena"),
            int((ficha.get("testes") or {}).get("passou", 0)),
            int((ficha.get("testes") or {}).get("total", 0)),
            now,
        )
        if existente:
            self.x(
                """UPDATE tools SET nome=?, repo=?, commit_sha=?, licenca=?, capacidades=?, ficha=?, estado=?,
                   testes_ok=?, testes_total=?, atualizado=? WHERE id=?""",
                (*valores, tid),
            )
        else:
            self.x(
                """INSERT INTO tools (nome,repo,commit_sha,licenca,capacidades,ficha,estado,testes_ok,testes_total,atualizado,id,criado_em)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (*valores, tid, now),
            )
        return tid

    def tools(self, estado: str | None = None) -> list[dict]:
        if estado:
            rows = self.q("SELECT * FROM tools WHERE estado=? ORDER BY atualizado DESC", (estado,))
        else:
            rows = self.q("SELECT * FROM tools ORDER BY atualizado DESC")
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["ficha"] = json.loads(d.get("ficha") or "{}")
            except Exception:
                d["ficha"] = {}
            try:
                d["capacidades"] = json.loads(d.get("capacidades") or "[]")
            except Exception:
                d["capacidades"] = []
            out.append(d)
        return out

    def tool(self, tid: str) -> dict | None:
        for t in self.tools():
            if t["id"] == tid:
                return t
        return None

    def set_tool_estado(self, tid: str, estado: str) -> None:
        self.x("UPDATE tools SET estado=?, atualizado=? WHERE id=?", (estado, time.time(), tid))

    def registrar_uso_tool(self, tid: str, agente: str, ok: bool, ms: int = 0, erro: str = "") -> None:
        self.x(
            "INSERT INTO tool_uses (id,tool_id,agente,ok,ms,erro,ts) VALUES (?,?,?,?,?,?,?)",
            (_uid("u"), tid, agente, 1 if ok else 0, ms, erro[:300], time.time()),
        )
        col = "usos_ok" if ok else "usos_falha"
        self.x(f"UPDATE tools SET {col}={col}+1, atualizado=? WHERE id=?", (time.time(), tid))
        row = self.one("SELECT usos_ok, usos_falha, estado FROM tools WHERE id=?", (tid,))
        if row:
            if row["usos_falha"] >= 3 and row["estado"] in ("quarentena", "observacao", "oficial"):
                self.set_tool_estado(tid, "aposentada")
            elif row["usos_ok"] >= 5 and row["estado"] == "observacao":
                self.set_tool_estado(tid, "oficial")

    # ------------------------------------------------------------------ reputação
    def reputacao_agente(self, agente: str, dominio: str) -> dict:
        row = self.one("SELECT * FROM reputation WHERE agente=? AND dominio=?", (agente, dominio))
        if not row:
            return {"agente": agente, "dominio": dominio, "tarefas": 0, "acertos": 0, "brier_soma": 0.0, "brier_n": 0, "tokens": 0}
        return dict(row)

    def reputacao_valor(self, agente: str, dominio: str) -> float:
        """0..1 — começa em 0.5 para ninguém ser punido por ser novo."""
        r = self.reputacao_agente(agente, dominio)
        if r["tarefas"] < 2:
            return 0.5
        base = r["acertos"] / max(1, r["tarefas"])
        if r["brier_n"]:
            brier = r["brier_soma"] / r["brier_n"]
            base = (base + (1 - min(1.0, brier))) / 2
        return max(0.05, min(1.0, base))

    def pontuar(self, agente: str, dominio: str, confianca_declarada: float, acertou: bool, tokens: int = 0) -> None:
        r = self.reputacao_agente(agente, dominio)
        brier = (confianca_declarada - (1.0 if acertou else 0.0)) ** 2
        self.x(
            """INSERT INTO reputation (agente,dominio,tarefas,acertos,brier_soma,brier_n,tokens,atualizado)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(agente,dominio) DO UPDATE SET
                 tarefas=tarefas+1, acertos=acertos+?, brier_soma=brier_soma+?, brier_n=brier_n+1,
                 tokens=tokens+?, atualizado=?""",
            (
                agente, dominio, 1, 1 if acertou else 0, brier, 1, tokens, time.time(),
                1 if acertou else 0, brier, tokens, time.time(),
            ),
        )

    def reputacao_todas(self) -> list[dict]:
        rows = self.q("SELECT * FROM reputation ORDER BY tarefas DESC")
        out = []
        for r in rows:
            d = dict(r)
            d["brier"] = round(d["brier_soma"] / d["brier_n"], 3) if d["brier_n"] else None
            d["taxa"] = round(d["acertos"] / d["tarefas"], 3) if d["tarefas"] else None
            out.append(d)
        return out

    # ------------------------------------------------------------------ memória
    def add_memory(
        self,
        tipo: str,
        texto: str,
        dominio: str = "geral",
        confianca: str = "media",
        evidencia: dict | None = None,
        tainted: bool = False,
    ) -> str | None:
        h = text_hash(texto)[:16]
        if self.one("SELECT id FROM memory WHERE hash=?", (h,)):
            return None
        # dedupe semântico simples: se 80% das palavras coincidem, não entra
        palavras = set(_norm(texto).split())
        for row in self.q("SELECT texto FROM memory WHERE dominio=? AND estado!='arquivada' LIMIT 200", (dominio,)):
            outras = set(_norm(row["texto"]).split())
            if not palavras or not outras:
                continue
            inter = len(palavras & outras)
            if inter / max(len(palavras), len(outras)) > 0.8:
                return None
        mid = _uid("mem")
        self.x(
            """INSERT INTO memory (id,tipo,texto,dominio,confianca,estado,evidencia,hash,tainted,criado_em,revisar_em)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                mid, tipo, texto[:400], dominio, confianca, "provisoria",
                json.dumps(evidencia or {}, ensure_ascii=False), h, 1 if tainted else 0,
                time.time(), time.time() + 30 * 86400,
            ),
        )
        return mid

    def mem(self, estado: str | None = None, dominio: str | None = None, limite: int = 300) -> list[dict]:
        sql = "SELECT * FROM memory WHERE 1=1"
        args: list[Any] = []
        if estado:
            sql += " AND estado=?"
            args.append(estado)
        if dominio:
            sql += " AND dominio=?"
            args.append(dominio)
        sql += " ORDER BY criado_em DESC LIMIT ?"
        args.append(limite)
        out = []
        for r in self.q(sql, args):
            d = dict(r)
            try:
                d["evidencia"] = json.loads(d.get("evidencia") or "{}")
            except Exception:
                d["evidencia"] = {}
            out.append(d)
        return out

    def set_memoria_estado(self, mid: str, estado: str, motivo: str = "") -> None:
        self.x("UPDATE memory SET estado=?, revisar_em=? WHERE id=?", (estado, time.time() + 30 * 86400, mid))
        if motivo:
            self.x("UPDATE memory SET revogada_por=? WHERE id=?", (motivo[:300], mid))

    def reforcar_memoria(self, mid: str, acertou: bool) -> None:
        col = "acertos" if acertou else "usos"
        self.x(f"UPDATE memory SET usos=usos+1, {col}={col}+1 WHERE id=?", (mid,))

    def licoes_ativas(self, dominio: str, limite: int = 25) -> list[dict]:
        rows = self.q(
            """SELECT * FROM memory
               WHERE estado IN ('estavel','provisoria') AND dominio IN (?, 'geral')
               ORDER BY CASE estado WHEN 'estavel' THEN 0 ELSE 1 END, usos DESC LIMIT ?""",
            (dominio, limite),
        )
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ eventos
    def add_event(self, sid: str, tipo: str, payload: dict | None = None) -> int:
        cur = self.conn.execute(
            "INSERT INTO events (sessao,tipo,payload,ts) VALUES (?,?,?,?)",
            (sid, tipo, json.dumps(payload or {}, ensure_ascii=False), time.time()),
        )
        self.conn.commit()
        return int(cur.lastrowid or 0)

    def events(self, sid: str, desde: int = 0, limite: int = 4000) -> list[dict]:
        rows = self.q("SELECT * FROM events WHERE sessao=? AND seq>? ORDER BY seq LIMIT ?", (sid, desde, limite))
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["payload"] = json.loads(d.get("payload") or "{}")
            except Exception:
                d["payload"] = {}
            out.append(d)
        return out

    def ultimo_seq(self, sid: str) -> int:
        row = self.one("SELECT COALESCE(MAX(seq),0) AS s FROM events WHERE sessao=?", (sid,))
        return int(row["s"] if row else 0)

    # ------------------------------------------------------------------ bench
    def add_bench(self, rotulo: str, resultado: dict, media: float) -> str:
        bid = _uid("b")
        self.x(
            "INSERT INTO bench_runs (id,rotulo,resultado,media,ts) VALUES (?,?,?,?,?)",
            (bid, rotulo, json.dumps(resultado, ensure_ascii=False), media, time.time()),
        )
        return bid

    def benchs(self, limite: int = 20) -> list[dict]:
        out = []
        for r in self.q("SELECT * FROM bench_runs ORDER BY ts DESC LIMIT ?", (limite,)):
            d = dict(r)
            try:
                d["resultado"] = json.loads(d.get("resultado") or "{}")
            except Exception:
                d["resultado"] = {}
            out.append(d)
        return out

    # ------------------------------------------------------------------ manutenção
    def snapshot(self, sid: str) -> dict:
        s = self.get_sessao(sid) or {}
        return {
            "sessao": s,
            "agentes": self.agentes(sid),
            "claims": self.claims(sid, limite=1000),
            "sources": self.sources(sid),
            "conflitos": self.conflitos(sid),
            "tasks": self.tasks(sid),
            "becos": self.becos(sid),
            "messages": self.messages(sid, limite=1000),
            "artefatos": [
                {**a, "conteudo": self.conteudo_artefato(a["id"])} for a in self.artefatos(sid)
            ],
        }

    def expirar(self) -> int:
        """Apaga sessões vencidas (mantendo snapshots em disco)."""
        agora = time.time()
        rows = self.q("SELECT id FROM sessions WHERE expira_em IS NOT NULL AND expira_em < ?", (agora,))
        n = 0
        for r in rows:
            sid = r["id"]
            for tabela in ("claims", "sources", "conflicts", "artifacts", "artifact_versions", "tasks",
                           "messages", "dead_ends", "events", "agentes"):
                if tabela == "artifact_versions":
                    self.x(
                        "DELETE FROM artifact_versions WHERE artifact_id IN (SELECT id FROM artifacts WHERE sessao=?)",
                        (sid,),
                    )
                elif tabela == "agentes":
                    self.x("DELETE FROM agentes WHERE sessao=?", (sid,))
                else:
                    self.x(f"DELETE FROM {tabela} WHERE sessao=?", (sid,))
            self.x("DELETE FROM sessions WHERE id=?", (sid,))
            n += 1
        return n

    def tamanho_mb(self) -> float:
        try:
            return round(self.path.stat().st_size / 1_048_576, 2)
        except OSError:
            return 0.0
