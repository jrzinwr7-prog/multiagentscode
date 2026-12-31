"""
Cliente LLM genérico para qualquer provedor compatível com a API da OpenAI.

Recursos:
  * streaming token a token (com callback assíncrono)
  * suporte a modelos "que pensam" (reasoning_content) num canal separado
  * rotação automática entre múltiplas chaves do mesmo provedor
  * backoff exponencial + cooldown por modelo quando bate rate limit
  * fallback automático de parâmetros (max_tokens <-> max_completion_tokens)
"""
from __future__ import annotations

import asyncio
import json
import random
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import httpx

from .catalog import Provider, resolve_provider
from .config import Settings
from .models import AgentSpec

DeltaCb = Callable[[str, str], Awaitable[None]]


class LLMError(Exception):
    def __init__(self, message: str, *, retryable: bool = False, status: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


@dataclass
class LLMResult:
    ok: bool
    text: str = ""
    provider: str = ""
    model: str = ""
    elapsed: float = 0.0
    thought: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    error: str = ""
    attempts: int = 0

    def chars(self) -> int:
        return len(self.text)


# --------------------------------------------------------------------- utilidades
def extract_json(text: str) -> Any:
    """Acha o primeiro objeto/lista JSON dentro de um texto livre."""
    if not text:
        raise ValueError("texto vazio")
    raw = text.strip()
    if raw.startswith("```"):
        # remove cerca markdown
        parts = raw.split("```")
        for part in parts:
            chunk = part.strip()
            if not chunk:
                continue
            if chunk.lower().startswith("json"):
                chunk = chunk[4:].strip()
            if chunk.startswith(("{", "[")):
                raw = chunk
                break
    try:
        return json.loads(raw)
    except Exception:
        pass
    # varredura por balanceamento de chaves
    for opener, closer in (("{", "}"), ("[", "]")):
        start = raw.find(opener)
        if start == -1:
            continue
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(raw)):
            ch = raw[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    candidate = raw[start : i + 1]
                    try:
                        return json.loads(candidate)
                    except Exception:
                        break
    raise ValueError("nenhum JSON válido encontrado")


def strip_code_fences(text: str) -> str:
    out = text.strip()
    if out.startswith("```"):
        lines = out.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        out = "\n".join(lines)
    return out.strip()


# --------------------------------------------------------------------- cliente
class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.timeout, connect=15.0),
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
            follow_redirects=True,
        )
        self._sem = asyncio.Semaphore(settings.concurrency)
        self._key_idx: dict[str, int] = {}
        self._cooldown: dict[str, float] = {}  # "slug:model" -> timestamp liberado
        self._lock = asyncio.Lock()

    async def aclose(self) -> None:
        await self._http.aclose()

    # ---------------------------------------------------------------- chaves
    async def _next_key(self, slug: str) -> str:
        keys = self.settings.keys_for(slug)
        if not keys:
            return ""
        async with self._lock:
            idx = self._key_idx.get(slug, 0)
            self._key_idx[slug] = (idx + 1) % len(keys)
        return keys[idx]

    def _wait_time(self, slug: str, model: str) -> float:
        until = self._cooldown.get(f"{slug}:{model}", 0.0)
        return max(0.0, until - time.time())

    def _set_cooldown(self, slug: str, model: str, seconds: float) -> None:
        self._cooldown[f"{slug}:{model}"] = time.time() + seconds

    # ---------------------------------------------------------------- headers
    def _headers(self, provider: Provider, key: str) -> dict[str, str]:
        h = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "User-Agent": "SuperAgente/1.0",
        }
        if key:
            h["Authorization"] = f"Bearer {key}"
        for k, v in provider.headers:
            h[k] = v
        return h

    # ---------------------------------------------------------------- modelos
    async def list_models(self, slug: str) -> list[str]:
        provider = resolve_provider(slug)
        if provider is None:
            raise LLMError(f"provedor desconhecido: {slug}")
        key = await self._next_key(provider.slug)
        if provider.requires_key and not key:
            raise LLMError("chave ausente", status=401)
        url = f"{provider.base_url.rstrip('/')}/models"
        try:
            r = await self._http.get(url, headers=self._headers(provider, key), timeout=20.0)
            if r.status_code >= 400:
                raise LLMError(f"HTTP {r.status_code}: {r.text[:160]}", status=r.status_code)
            data = r.json()
        except httpx.HTTPError as exc:
            raise LLMError(f"falha de rede: {exc}") from exc
        items = data.get("data", data if isinstance(data, list) else [])
        ids = [str(m.get("id", "")) for m in items if isinstance(m, dict) and m.get("id")]
        return sorted(ids)

    # ---------------------------------------------------------------- chat
    async def chat(
        self,
        agent: AgentSpec,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        on_delta: DeltaCb | None = None,
        timeout: float | None = None,
        kind: str = "",
        hint: dict[str, Any] | None = None,  # usado só pelo modo demo
    ) -> LLMResult:
        provider = resolve_provider(agent.provider)
        started = time.time()
        if provider is None:
            return LLMResult(ok=False, error=f"provedor desconhecido: {agent.provider}")

        if not provider.requires_key and not self.settings.keys_for(provider.slug):
            pass  # provedores sem chave, seguem normalmente

        wait = self._wait_time(provider.slug, agent.model)
        if wait > 0:
            await asyncio.sleep(min(wait, 6.0))

        result = LLMResult(ok=False, provider=provider.slug, model=agent.model, elapsed=0.0)
        last_error = "erro desconhecido"

        for attempt in range(1, 4):
            result.attempts = attempt
            key = await self._next_key(provider.slug)
            if provider.requires_key and not key:
                return LLMResult(
                    ok=False,
                    provider=provider.slug,
                    model=agent.model,
                    error="sem chave de API configurada",
                    elapsed=time.time() - started,
                    attempts=attempt,
                )
            try:
                text, thought, usage = await self._stream_once(
                    provider,
                    key,
                    agent,
                    messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    on_delta=on_delta,
                    timeout=timeout,
                )
                result.ok = True
                result.text = text
                result.thought = thought
                result.tokens_in, result.tokens_out = usage
                result.elapsed = time.time() - started
                self._cooldown.pop(f"{provider.slug}:{agent.model}", None)
                return result
            except LLMError as exc:
                last_error = str(exc)
                if exc.status == 429:
                    self._set_cooldown(provider.slug, agent.model, 20.0 * attempt)
                if not exc.retryable or attempt == 3:
                    break
                await asyncio.sleep((0.8 * attempt) + random.uniform(0, 0.6))
            except (httpx.HTTPError, asyncio.TimeoutError) as exc:
                last_error = f"rede: {type(exc).__name__} {exc}".strip()
                if attempt == 3:
                    break
                await asyncio.sleep(0.8 * attempt)

        result.error = last_error
        result.elapsed = time.time() - started
        return result

    # ---------------------------------------------------------------- streaming
    async def _stream_once(
        self,
        provider: Provider,
        key: str,
        agent: AgentSpec,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None,
        temperature: float | None,
        on_delta: DeltaCb | None,
        timeout: float | None,
        token_param: str | None = None,
    ) -> tuple[str, str, tuple[int, int]]:
        param = token_param or provider.token_param
        payload: dict[str, Any] = {
            "model": agent.model,
            "messages": messages,
            "stream": True,
            "temperature": self.settings.temperature if temperature is None else temperature,
        }
        if param:
            payload[param] = max_tokens or self.settings.max_tokens

        url = f"{provider.base_url.rstrip('/')}/chat/completions"
        headers = self._headers(provider, key)
        text_parts: list[str] = []
        thought_parts: list[str] = []
        usage = (0, 0)
        async with self._sem:
            try:
                async with self._http.stream(
                    "POST",
                    url,
                    headers=headers,
                    json=payload,
                    timeout=httpx.Timeout(timeout or self.settings.timeout, connect=15.0),
                ) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        lower = body.lower()
                        if resp.status_code == 400 and param and ("max_tokens" in lower or "max_completion" in lower):
                            alt = "max_completion_tokens" if param == "max_tokens" else "max_tokens"
                            return await self._stream_once(
                                provider,
                                key,
                                agent,
                                messages,
                                max_tokens=max_tokens,
                                temperature=temperature,
                                on_delta=on_delta,
                                timeout=timeout,
                                token_param=alt,
                            )
                        retryable = resp.status_code in (408, 409, 425, 429) or resp.status_code >= 500
                        raise LLMError(
                            f"HTTP {resp.status_code}: {body[:220]}",
                            retryable=retryable,
                            status=resp.status_code,
                        )

                    async for line in resp.aiter_lines():
                        line = line.strip()
                        if not line or line.startswith(":"):
                            continue
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data in ("[DONE]", "DONE", ""):
                            continue
                        try:
                            obj = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(obj, dict) and obj.get("error"):
                            raise LLMError(f"erro do provedor: {str(obj['error'])[:200]}")
                        choices = obj.get("choices") or []
                        if not choices:
                            if obj.get("usage"):
                                usage = (
                                    int(obj["usage"].get("prompt_tokens") or 0),
                                    int(obj["usage"].get("completion_tokens") or 0),
                                )
                            continue
                        choice = choices[0] or {}
                        delta = choice.get("delta") or choice.get("message") or {}
                        piece = delta.get("content")
                        reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                        if isinstance(piece, list):  # alguns provedores mandam blocos
                            piece = "".join(str(p.get("text", "")) for p in piece if isinstance(p, dict))
                        if reasoning:
                            thought_parts.append(str(reasoning))
                            if on_delta:
                                await on_delta(str(reasoning), "thought")
                        if piece:
                            text_parts.append(str(piece))
                            if on_delta:
                                await on_delta(str(piece), "content")
                        if obj.get("usage"):
                            usage = (
                                int(obj["usage"].get("prompt_tokens") or 0),
                                int(obj["usage"].get("completion_tokens") or 0),
                            )
            except httpx.HTTPError as exc:
                raise LLMError(f"rede: {type(exc).__name__}", retryable=True) from exc
            except asyncio.TimeoutError as exc:
                raise LLMError("timeout", retryable=True) from exc

        text = "".join(text_parts).strip()
        if not text:
            raise LLMError("resposta vazia do modelo", retryable=True)
        return text, "".join(thought_parts), usage
