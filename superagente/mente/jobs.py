"""
Fila de sessões + barramento de eventos.

Uma sessão de 20 minutos não pode depender da aba estar aberta. Então:
  • a sessão roda como job em background (fila serial: 1 por vez)
  • todo evento é gravado no SQLite (append-only) → replay e retomada
  • quem abre a tela recebe o histórico e depois o ao vivo (SSE)
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from .conselho import Conselho
from .db import DB


class Trabalhos:
    def __init__(self, db: DB, conselho: Conselho):
        self.db = db
        self.conselho = conselho
        self.fila: asyncio.Queue[str] = asyncio.Queue()
        self.tasks: dict[str, asyncio.Task] = {}
        self.assinantes: dict[str, list[asyncio.Queue]] = {}
        self._worker: asyncio.Task | None = None
        self.pendentes: set[str] = set()
        self.rodando: str | None = None
        self.iniciado_em: float = 0.0

    # ------------------------------------------------------------------ ciclo
    async def iniciar(self) -> None:
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._loop())
        await self._recuperar()

    async def _recuperar(self) -> None:
        """Sessões que ficaram abertas (queda de luz, fechar o app) voltam para a fila."""
        for sess in self.db.sessoes_abertas():
            if sess["estado"] in ("fila", "interrompida"):
                await self.enfileirar(sess["id"])

    async def _loop(self) -> None:
        while True:
            sid = await self.fila.get()
            sess = self.db.get_sessao(sid)
            if not sess or sess["estado"] in ("concluida", "abortada"):
                self.fila.task_done()
                continue
            self.pendentes.discard(sid)
            self.rodando = sid
            self.iniciado_em = time.time()
            self.db.set_sessao(sid, estado="executando", iniciado_em=time.time())

            async def emit(ev: dict[str, Any], _sid=sid) -> None:
                await self.emitir(_sid, ev)

            task = asyncio.create_task(self._rodar(sid, emit))
            self.tasks[sid] = task
            try:
                await task
            except asyncio.CancelledError:
                self.db.set_sessao(sid, estado="interrompida")
                await self.emitir(sid, {"type": "sessao_interrompida", "sid": sid})
            except Exception as exc:  # noqa: BLE001
                self.db.set_sessao(sid, estado="falhou", erro=f"{type(exc).__name__}: {exc}")
                await self.emitir(sid, {"type": "erro", "msg": str(exc)})
            finally:
                self.tasks.pop(sid, None)
                self.rodando = None
                self.fila.task_done()

    async def _rodar(self, sid: str, emit) -> None:
        await self.conselho.executar(sid, emit)

    # ------------------------------------------------------------------ API
    async def enfileirar(self, sid: str) -> bool:
        """Coloca na fila uma única vez (a recuperação no boot não duplica trabalho)."""
        if sid in self.pendentes or self.rodando == sid:
            return False
        self.pendentes.add(sid)
        self.db.set_sessao(sid, estado="fila")
        await self.emitir(sid, {"type": "sessao_na_fila", "sid": sid, "posicao": self.fila.qsize() + 1})
        await self.fila.put(sid)
        return True

    async def cancelar(self, sid: str) -> bool:
        task = self.tasks.get(sid)
        if task and not task.done():
            task.cancel()
            return True
        sess = self.db.get_sessao(sid)
        if sess and sess["estado"] == "fila":
            self.pendentes.discard(sid)
            self.db.set_sessao(sid, estado="abortada", encerrado_em=time.time())
            await self.emitir(sid, {"type": "sessao_abortada", "sid": sid})
            return True
        return False

    async def retomar(self, sid: str) -> bool:
        sess = self.db.get_sessao(sid)
        if not sess or sess["estado"] in ("executando", "fila"):
            return False
        self.db.set_sessao(sid, estado="fila", erro="")
        await self.enfileirar(sid)
        return True

    # ------------------------------------------------------------------ eventos
    async def emitir(self, sid: str, ev: dict[str, Any]) -> None:
        seq = self.db.add_event(sid, ev.get("type", "?"), ev)
        payload = {**ev, "seq": seq, "ts": time.time(), "sid": sid}
        for q in list(self.assinantes.get(sid, [])):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    def assinar(self, sid: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=3000)
        self.assinantes.setdefault(sid, []).append(q)
        return q

    def desassinar(self, sid: str, q: asyncio.Queue) -> None:
        lista = self.assinantes.get(sid, [])
        if q in lista:
            lista.remove(q)

    def eventos(self, sid: str, desde: int = 0, limite: int = 3000) -> list[dict]:
        return self.db.events(sid, desde, limite)

    # ------------------------------------------------------------------ status
    def status(self) -> dict[str, Any]:
        return {
            "rodando": bool(self.rodando),
            "sessao": self.rodando,
            "na_fila": self.fila.qsize(),
            "segundos_no_job": round(time.time() - self.iniciado_em, 1) if self.rodando else 0,
            "ativas": len([t for t in self.tasks.values() if not t.done()]),
        }

    async def desligar(self) -> None:
        for task in list(self.tasks.values()):
            task.cancel()
        if self._worker:
            self._worker.cancel()
        for sid in list(self.tasks):
            try:
                self.db.set_sessao(sid, estado="interrompida")
            except Exception:
                pass
