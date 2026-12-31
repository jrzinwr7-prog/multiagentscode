"""
Configuração do SuperAgente.

Ordem de precedência para chaves de API:
  1. chaves definidas em tempo de execução pela interface (POST /api/keys)
  2. arquivo .env na raiz do projeto
  3. variáveis de ambiente do sistema

Chaves múltiplas são suportadas: `GROQ_API_KEY="k1,k2,k3"` ou
`SA_KEYS_GROQ="k1 k2"`. O cliente faz rotação automática entre elas, o que
multiplica sua cota gratuita.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"


def _load_dotenv(path: Path = ENV_PATH) -> None:
    if not path.exists():
        return
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and (k not in os.environ or not os.environ[k]):
                os.environ[k] = v
    except OSError:
        pass


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "sim", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


def _split_keys(raw: str) -> list[str]:
    if not raw:
        return []
    parts: list[str] = []
    for chunk in raw.replace(";", ",").replace("\n", ",").replace(" ", ",").split(","):
        head = chunk.strip()
        if len(head) >= 8 and not head.lower().startswith(("http", "#")):
            parts.append(head)
    # dedupe preservando ordem
    seen: set[str] = set()
    out: list[str] = []
    for k in parts:
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out


@dataclass
class Settings:
    host: str = "0.0.0.0"
    port: int = 8000
    demo: str = "auto"  # auto | on | off
    default_agents: int = 3
    max_agents: int = 6
    default_depth: str = "padrao"  # rapido | padrao | profundo
    max_tokens: int = 1400
    temperature: float = 0.6
    timeout: float = 120.0
    concurrency: int = 8
    research: bool = True
    research_timeout: float = 12.0
    log_level: str = "info"
    language: str = "pt-BR"
    runtime_keys: dict[str, list[str]] = field(default_factory=dict)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    # ------------------------------------------------------------------ chaves
    def keys_for(self, slug: str) -> list[str]:
        from .catalog import resolve_provider

        provider = resolve_provider(slug)
        if provider is None:
            return []
        with self._lock:
            runtime = list(self.runtime_keys.get(provider.slug, []))
        if runtime:
            return runtime
        collected: list[str] = []
        for var in provider.key_env:
            collected.extend(_split_keys(os.getenv(var, "")))
        for var in (f"SA_KEYS_{provider.slug.upper()}", f"SA_KEYS_{provider.slug.replace('-', '_').upper()}"):
            collected.extend(_split_keys(os.getenv(var, "")))
        seen: set[str] = set()
        out: list[str] = []
        for k in collected:
            if k not in seen:
                seen.add(k)
                out.append(k)
        return out

    def set_keys(self, slug: str, keys: list[str], persist: bool = False) -> int:
        from .catalog import resolve_provider

        provider = resolve_provider(slug)
        if provider is None:
            raise ValueError(f"provedor desconhecido: {slug}")
        clean = [k.strip() for k in keys if k and len(k.strip()) >= 8]
        with self._lock:
            if clean:
                self.runtime_keys[provider.slug] = clean
            else:
                self.runtime_keys.pop(provider.slug, None)
        if persist:
            self._persist_keys(provider.slug, clean, provider.key_env)
        return len(clean)

    def _persist_keys(self, slug: str, keys: list[str], env_vars: tuple[str, ...]) -> None:
        var = env_vars[0] if env_vars else f"SA_KEYS_{slug.upper()}"
        payload = ",".join(keys)
        lines: list[str] = []
        if ENV_PATH.exists():
            lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
        found = False
        for i, line in enumerate(lines):
            if line.strip().startswith(f"{var}="):
                lines[i] = f'{var}="{payload}"'
                found = True
                break
        if not found:
            lines.append(f'{var}="{payload}"')
        try:
            ENV_PATH.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
        except OSError:
            pass
        os.environ[var] = payload

    def has_keys(self, slug: str) -> bool:
        return bool(self.keys_for(slug))

    def configured_providers(self) -> list[str]:
        """Provedores realmente prontos para uso real.

        Só conta quem exige (e tem) chave. Provedores sem chave (Pollinations,
        Ollama) continuam disponíveis, mas precisam ser escolhidos de propósito
        no elenco — assim ninguém cai num modo "meio real, meio offline".
        """
        from .catalog import PROVIDERS

        return [p.slug for p in PROVIDERS if p.requires_key and self.has_keys(p.slug)]

    @property
    def demo_forced(self) -> bool:
        return self.demo.strip().lower() in {"1", "true", "on", "sim", "yes"}

    @property
    def demo_disabled(self) -> bool:
        return self.demo.strip().lower() in {"0", "false", "off", "nao", "no"}

    def provider_status(self) -> dict[str, bool]:
        from .catalog import PROVIDERS

        return {p.slug: self.has_keys(p.slug) for p in PROVIDERS}


def load_settings() -> Settings:
    _load_dotenv()
    s = Settings(
        host=os.getenv("SA_HOST", "0.0.0.0"),
        port=_env_int("SA_PORT", 8000),
        demo=os.getenv("SA_DEMO", "auto"),
        default_agents=_env_int("SA_AGENTS", 3),
        max_agents=max(2, _env_int("SA_MAX_AGENTS", 6)),
        default_depth=os.getenv("SA_DEPTH", "padrao"),
        max_tokens=_env_int("SA_MAX_TOKENS", 1400),
        temperature=float(os.getenv("SA_TEMPERATURE", "0.6") or 0.6),
        timeout=float(os.getenv("SA_TIMEOUT", "120") or 120),
        concurrency=max(1, _env_int("SA_CONCURRENCY", 8)),
        research=_env_bool("SA_RESEARCH", True),
        log_level=os.getenv("SA_LOG", "info"),
        language=os.getenv("SA_LANGUAGE", "pt-BR"),
    )
    return s


SETTINGS = load_settings()
