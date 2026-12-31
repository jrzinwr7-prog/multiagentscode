"""Armazenamento das execuções + barramento de eventos (SSE fan-out)."""
from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from typing import Any

from .models import RunState

MAX_EVENTS = 5000
MAX_RUNS = 40


class RunRecord:
    def __init__(self, state: RunState):
        self.state = state
        self.events: list[dict[str, Any]] = []
        self.subscribers: list[asyncio.Queue] = []
        self.done = False
        self.created = time.time()
        self.task: asyncio.Task | None = None

    async def emit(self, event: dict[str, Any]) -> None:
        self.events.append(event)
        if len(self.events) > MAX_EVENTS:
            del self.events[: len(self.events) - MAX_EVENTS]
        for q in list(self.subscribers):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=4000)
        self.subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        if q in self.subscribers:
            self.subscribers.remove(q)

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.state.id,
            "question": self.state.question[:180],
            "agents": [a.public() for a in self.state.agents],
            "final": self.state.final[:400],
            "ok": self.state.ok,
            "demo": self.state.demo,
            "elapsed": round(time.time() - self.state.started, 1),
            "created": self.created,
            "done": self.done,
            "error": self.state.error,
        }


class RunStore:
    def __init__(self) -> None:
        self.runs: OrderedDict[str, RunRecord] = OrderedDict()

    def add(self, state: RunState) -> RunRecord:
        rec = RunRecord(state)
        self.runs[state.id] = rec
        while len(self.runs) > MAX_RUNS:
            old_id, old = next(iter(self.runs.items()))
            if old.done:
                self.runs.pop(old_id, None)
            else:
                break
        return rec

    def get(self, run_id: str) -> RunRecord | None:
        return self.runs.get(run_id)

    def history(self) -> list[dict[str, Any]]:
        return [r.summary() for r in reversed(list(self.runs.values()))]

    def active_count(self) -> int:
        return sum(1 for r in self.runs.values() if not r.done)
