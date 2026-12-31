"""
Ferramenta de pesquisa web — sem chave, sem SDK, com degradação elegante.

Estratégia em cascata:
  1. Tavily / Brave / Serper (se você tiver a chave, é o melhor resultado)
  2. DuckDuckGo (lite e html)
  3. Wikipedia (API pública)
  4. URL direta citada na pergunta

Se nada responder (rede bloqueada, offline), o conselho continua sem dossiê e a
interface avisa. Pesquisa nunca derruba uma execução.
"""
from __future__ import annotations

import asyncio
import html as html_lib
import os
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import httpx

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


@dataclass
class Result:
    title: str
    url: str
    snippet: str = ""
    text: str = ""


@dataclass
class Dossier:
    text: str = ""
    sources: list[dict[str, str]] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    ok: bool = False
    note: str = ""


def html_to_text(raw: str, limit: int = 6000) -> str:
    if not raw:
        return ""
    out = re.sub(r"(?is)<(script|style|noscript|svg|head|iframe|form)[^>]*>.*?</\1>", " ", raw)
    out = re.sub(r"(?s)<!--.*?-->", " ", out)
    out = re.sub(r"(?i)</(p|div|li|h[1-6]|tr|br|section|article)>", "\n", out)
    out = re.sub(r"(?i)<br\s*/?>", "\n", out)
    out = re.sub(r"(?s)<[^>]+>", " ", out)
    out = html_lib.unescape(out)
    out = re.sub(r"[ \t\r\f\v]+", " ", out)
    out = re.sub(r"\n\s*\n+", "\n\n", out)
    lines = [ln.strip() for ln in out.splitlines() if len(ln.strip()) > 2]
    return "\n".join(lines)[:limit]


def _clean_url(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    if "duckduckgo.com/l/" in href:
        qs = parse_qs(urlparse(href).query)
        if qs.get("uddg"):
            return unquote(qs["uddg"][0])
    return href


class WebResearcher:
    def __init__(self, settings, client: httpx.AsyncClient | None = None):
        self.settings = settings
        self._own = client is None
        self.client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.research_timeout, connect=8.0),
            follow_redirects=True,
            headers={"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"},
        )

    async def aclose(self) -> None:
        if self._own:
            await self.client.aclose()

    # ------------------------------------------------------------------ busca
    async def _search_tavily(self, query: str) -> list[Result]:
        key = os.getenv("TAVILY_API_KEY", "").strip()
        if not key:
            return []
        r = await self.client.post(
            "https://api.tavily.com/search",
            json={"api_key": key, "query": query, "max_results": 5, "search_depth": "basic"},
            timeout=15.0,
        )
        if r.status_code >= 400:
            return []
        data = r.json()
        return [
            Result(item.get("title", ""), item.get("url", ""), item.get("content", "")[:600])
            for item in data.get("results", [])
        ]

    async def _search_brave(self, query: str) -> list[Result]:
        key = os.getenv("BRAVE_API_KEY", "").strip() or os.getenv("BRAVE_SEARCH_API_KEY", "").strip()
        if not key:
            return []
        r = await self.client.get(
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": query, "count": 5},
            headers={"X-Subscription-Token": key, "Accept": "application/json"},
            timeout=15.0,
        )
        if r.status_code >= 400:
            return []
        data = r.json()
        out = []
        for item in (data.get("web", {}) or {}).get("results", [])[:5]:
            out.append(Result(item.get("title", ""), item.get("url", ""), html_to_text(item.get("description", ""), 600)))
        return out

    async def _search_ddg(self, query: str) -> list[Result]:
        results: list[Result] = []
        # 1) endpoint lite (POST)
        try:
            r = await self.client.post(
                "https://lite.duckduckgo.com/lite/",
                data={"q": query, "kl": "br-pt"},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            if r.status_code == 200:
                results = self._parse_ddg(str(r.text))
        except (httpx.HTTPError, asyncio.TimeoutError):
            pass
        if results:
            return results
        # 2) endpoint html
        try:
            r = await self.client.get(f"https://html.duckduckgo.com/html/?q={quote_plus(query)}&kl=br-pt")
            if r.status_code == 200:
                results = self._parse_ddg(str(r.text))
        except (httpx.HTTPError, asyncio.TimeoutError):
            pass
        return results

    @staticmethod
    def _parse_ddg(page: str) -> list[Result]:
        out: list[Result] = []
        # resultado: <a class="result-link" href="...">título</a> ... <td class="result-snippet">texto</td>
        pattern = re.compile(
            r'<a[^>]+class="[^"]*result(?:-link|__a)[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            re.I | re.S,
        )
        snippets = re.findall(r'class="[^"]*result-snippet[^"]*"[^>]*>(.*?)</(?:td|div|a)>', page, re.I | re.S)
        for i, (href, title_html) in enumerate(pattern.findall(page)):
            url = _clean_url(html_lib.unescape(href))
            if not url.startswith("http"):
                continue
            title = html_to_text(title_html, 200) or url
            snippet = html_to_text(snippets[i], 500) if i < len(snippets) else ""
            out.append(Result(title, url, snippet))
        return out[:5]

    async def _search_wikipedia(self, query: str) -> list[Result]:
        out: list[Result] = []
        for lang in ("pt", "en"):
            try:
                r = await self.client.get(
                    f"https://{lang}.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": query,
                        "format": "json",
                        "srlimit": 3,
                    },
                )
                if r.status_code != 200:
                    continue
                for item in r.json().get("query", {}).get("search", []):
                    title = item.get("title", "")
                    snippet = html_to_text(item.get("snippet", ""), 400)
                    out.append(
                        Result(title, f"https://{lang}.wikipedia.org/wiki/{quote_plus(title.replace(' ', '_'))}", snippet)
                    )
            except (httpx.HTTPError, asyncio.TimeoutError, ValueError):
                continue
        return out[:4]

    async def search(self, query: str) -> list[Result]:
        for fn in (self._search_tavily, self._search_brave, self._search_ddg, self._search_wikipedia):
            try:
                found = await fn(query)
            except (httpx.HTTPError, asyncio.TimeoutError, ValueError):
                found = []
            if found:
                return found
        return []

    # ------------------------------------------------------------------ páginas
    async def fetch(self, url: str, limit: int = 5000) -> str:
        try:
            r = await self.client.get(url, timeout=httpx.Timeout(self.settings.research_timeout, connect=8.0))
            if r.status_code >= 400:
                return ""
            ctype = r.headers.get("content-type", "")
            if "html" not in ctype and "text" not in ctype:
                return ""
            return html_to_text(r.text, limit)
        except (httpx.HTTPError, asyncio.TimeoutError):
            return ""

    # ------------------------------------------------------------------ orquestra
    async def build_dossier(
        self,
        queries: list[str],
        emit=None,
        max_pages: int = 4,
    ) -> Dossier:
        queries = [q.strip() for q in queries if q and q.strip()][:4]
        if not queries:
            return Dossier(note="nenhuma consulta definida")

        async def one(q: str) -> list[Result]:
            res = await self.search(q)
            if emit:
                await emit({"type": "research_hit", "query": q, "found": len(res)})
            return res

        batches = await asyncio.gather(*[one(q) for q in queries], return_exceptions=True)
        seen: set[str] = set()
        results: list[Result] = []
        for batch in batches:
            if isinstance(batch, Exception):
                continue
            for res in batch:
                if res.url in seen or not res.url:
                    continue
                seen.add(res.url)
                results.append(res)

        if not results:
            return Dossier(
                queries=queries,
                ok=False,
                note="nenhum buscador respondeu (rede bloqueada ou offline)",
            )

        # baixa as páginas mais promissoras em paralelo
        header_results = results[:6]
        pages = await asyncio.gather(
            *[self.fetch(r.url, 4500) for r in header_results[: max(1, max_pages)]],
            return_exceptions=True,
        )
        filled = 0
        for res, page in zip(header_results, pages):
            if isinstance(page, str) and len(page) > 400:
                res.text = page
                filled += 1

        lines: list[str] = []
        sources: list[dict[str, str]] = []
        for i, res in enumerate(header_results, 1):
            body = res.text or res.snippet
            if not body:
                continue
            lines.append(f"[{i}] {res.title}\nURL: {res.url}\n{body[:1800]}")
            sources.append(
                {
                    "n": str(i),
                    "title": res.title[:160],
                    "url": res.url,
                    "snippet": (res.snippet or body)[:300],
                }
            )
        if emit:
            await emit({"type": "research_sources", "sources": sources, "queries": queries})
        return Dossier(
            text="\n\n".join(lines),
            sources=sources,
            queries=queries,
            ok=bool(lines),
            note=f"{len(sources)} fontes, {filled} páginas lidas",
        )
