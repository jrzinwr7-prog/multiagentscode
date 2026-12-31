"""
Catálogo de provedores de IA com camada gratuita.

Quase todos falam o dialeto OpenAI (`/chat/completions`), então um único
adaptador atende todos. Aqui ficam apenas metadados: URL base, variáveis de
ambiente que guardam as chaves, modelos conhecidos e o tier de capacidade.

tier 3 = cérebro de ponta  |  2 = bom  |  1 = leve/rápido
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ModelInfo:
    id: str
    tier: int = 2
    note: str = ""


@dataclass(frozen=True)
class Provider:
    slug: str
    name: str
    base_url: str
    models: tuple[ModelInfo, ...]
    key_env: tuple[str, ...] = ()
    console: str = ""
    free_note: str = ""
    requires_key: bool = True
    headers: tuple[tuple[str, str], ...] = ()
    token_param: str = "max_tokens"
    hint: str = ""


P = ModelInfo

PROVIDERS: tuple[Provider, ...] = (
    Provider(
        slug="groq",
        name="Groq",
        base_url="https://api.groq.com/openai/v1",
        key_env=("GROQ_API_KEY", "SA_GROQ_API_KEY"),
        console="https://console.groq.com/keys",
        free_note="Grátis e absurdamente rápido (LPU). ~10 modelos, milhares de req/dia.",
        models=(
            P("openai/gpt-oss-120b", 3, "raciocínio forte, muito rápido"),
            P("moonshotai/kimi-k2-instruct", 3, "ótimo em código"),
            P("llama-3.3-70b-versatile", 2, "o cavalo de batalha"),
            P("meta-llama/llama-4-maverick-17b-128e-instruct", 3, "MoE recente"),
            P("meta-llama/llama-4-scout-17b-16e-instruct", 2),
            P("qwen/qwen3-32b", 2),
            P("openai/gpt-oss-20b", 2),
            P("deepseek-r1-distill-llama-70b", 2, "raciocina em voz alta"),
            P("llama-3.1-8b-instant", 1, "velocíssimo, bom para planejar"),
        ),
    ),
    Provider(
        slug="gemini",
        name="Google Gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        key_env=("GEMINI_API_KEY", "GOOGLE_API_KEY", "SA_GEMINI_API_KEY"),
        console="https://aistudio.google.com/apikey",
        free_note="Free tier generoso no AI Studio, contexto gigante e visão.",
        models=(
            P("gemini-2.5-pro", 3, "topo de linha"),
            P("gemini-2.5-flash", 3, "melhor custo/benefício"),
            P("gemini-2.5-flash-lite", 2, "barato e rápido"),
            P("gemini-2.0-flash", 2),
            P("gemini-2.0-flash-lite", 1),
        ),
    ),
    Provider(
        slug="nvidia",
        name="NVIDIA NIM",
        base_url="https://integrate.api.nvidia.com/v1",
        key_env=("NVIDIA_API_KEY", "NVIDIA_NIM_API_KEY", "SA_NVIDIA_API_KEY"),
        console="https://build.nvidia.com/",
        free_note="1.000 créditos grátis, catálogo enorme (Llama, DeepSeek, Qwen, Nemotron).",
        models=(
            P("meta/llama-3.1-405b-instruct", 3, "405B de parâmetros"),
            P("deepseek-ai/deepseek-r1", 3, "raciocínio explícito"),
            P("deepseek-ai/deepseek-v3.1", 3),
            P("qwen/qwen3-235b-a22b", 3),
            P("nvidia/llama-3.3-nemotron-super-49b-v1", 2),
            P("meta/llama-3.3-70b-instruct", 2),
            P("mistralai/mistral-small-3.1-24b-instruct-2503", 2),
            P("google/gemma-3-27b-it", 2),
            P("microsoft/phi-4-mini-instruct", 1),
        ),
    ),
    Provider(
        slug="cerebras",
        name="Cerebras",
        base_url="https://api.cerebras.ai/v1",
        key_env=("CEREBRAS_API_KEY", "SA_CEREBRAS_API_KEY"),
        console="https://cloud.cerebras.ai/",
        free_note="Inferência em wafer: ~2.000 tokens/s. Free tier diário.",
        models=(
            P("gpt-oss-120b", 3),
            P("llama-3.3-70b", 2),
            P("qwen-3-32b", 2),
            P("llama3.1-8b", 1),
        ),
    ),
    Provider(
        slug="openrouter",
        name="OpenRouter",
        base_url="https://openrouter.ai/api/v1",
        key_env=("OPENROUTER_API_KEY", "SA_OPENROUTER_API_KEY"),
        console="https://openrouter.ai/keys",
        free_note="Uma chave = dezenas de modelos ':free' de vários laboratórios.",
        headers=(
            ("HTTP-Referer", "https://github.com/superagente"),
            ("X-Title", "SuperAgente"),
        ),
        models=(
            P("deepseek/deepseek-chat-v3.1:free", 3),
            P("deepseek/deepseek-r1:free", 3),
            P("qwen/qwen3-235b-a22b:free", 3),
            P("moonshotai/kimi-k2:free", 3),
            P("z-ai/glm-4.5-air:free", 2),
            P("meta-llama/llama-3.3-70b-instruct:free", 2),
            P("google/gemma-3-27b-it:free", 2),
            P("mistralai/mistral-small-3.2-24b-instruct:free", 2),
            P("openai/gpt-oss-20b:free", 2),
        ),
    ),
    Provider(
        slug="mistral",
        name="Mistral",
        base_url="https://api.mistral.ai/v1",
        key_env=("MISTRAL_API_KEY", "SA_MISTRAL_API_KEY"),
        console="https://console.mistral.ai/api-keys/",
        free_note="Plano 'Experiment' gratuito, europeu e rápido.",
        models=(
            P("mistral-large-latest", 3),
            P("mistral-small-latest", 2),
            P("open-mistral-nemo", 1),
            P("ministral-8b-latest", 1),
        ),
    ),
    Provider(
        slug="sambanova",
        name="SambaNova",
        base_url="https://api.sambanova.ai/v1",
        key_env=("SAMBANOVA_API_KEY", "SA_SAMBANOVA_API_KEY"),
        console="https://cloud.sambanova.ai/apis",
        free_note="Free tier com modelos grandes (Llama 405B, DeepSeek R1).",
        models=(
            P("Meta-Llama-3.3-70B-Instruct", 2),
            P("Llama-4-Maverick-17B-128E-Instruct", 3),
            P("DeepSeek-R1-0528", 3),
            P("Qwen3-32B", 2),
        ),
    ),
    Provider(
        slug="together",
        name="Together AI",
        base_url="https://api.together.xyz/v1",
        key_env=("TOGETHER_API_KEY", "SA_TOGETHER_API_KEY"),
        console="https://api.together.ai/settings/api-keys",
        free_note="Modelos '-Free' sem custo com rate limit modesto.",
        models=(
            P("meta-llama/Llama-3.3-70B-Instruct-Turbo-Free", 2),
            P("deepseek-ai/DeepSeek-R1-Distill-Llama-70B-free", 2),
        ),
    ),
    Provider(
        slug="github",
        name="GitHub Models",
        base_url="https://models.github.ai/inference",
        key_env=("GITHUB_TOKEN", "GH_TOKEN", "SA_GITHUB_API_KEY"),
        console="https://github.com/settings/tokens",
        free_note="Grátis com sua conta GitHub (PAT com scope 'models').",
        models=(
            P("openai/gpt-4.1", 3),
            P("openai/gpt-4.1-mini", 2),
            P("openai/gpt-4o-mini", 2),
            P("deepseek/DeepSeek-V3-0324", 3),
            P("meta/Llama-3.3-70B-Instruct", 2),
            P("mistral-ai/Mistral-Small-3.1", 2),
            P("xai/grok-3-mini", 2),
        ),
    ),
    Provider(
        slug="nebius",
        name="Nebius",
        base_url="https://api.studio.nebius.ai/v1",
        key_env=("NEBIUS_API_KEY", "SA_NEBIUS_API_KEY"),
        console="https://studio.nebius.ai/",
        free_note="Créditos iniciais, modelos open-source de ponta.",
        models=(
            P("deepseek-ai/DeepSeek-V3-0324", 3),
            P("Qwen/Qwen3-235B-A22B", 3),
            P("meta-llama/Llama-3.3-70B-Instruct", 2),
        ),
    ),
    Provider(
        slug="hyperbolic",
        name="Hyperbolic",
        base_url="https://api.hyperbolic.xyz/v1",
        key_env=("HYPERBOLIC_API_KEY", "SA_HYPERBOLIC_API_KEY"),
        console="https://app.hyperbolic.xyz/settings",
        free_note="Créditos grátis na criação da conta.",
        models=(
            P("deepseek-ai/DeepSeek-V3", 3),
            P("meta-llama/Llama-3.3-70B-Instruct", 2),
        ),
    ),
    Provider(
        slug="huggingface",
        name="Hugging Face",
        base_url="https://router.huggingface.co/v1",
        key_env=("HF_TOKEN", "HUGGINGFACE_API_KEY", "SA_HF_API_KEY"),
        console="https://huggingface.co/settings/tokens",
        free_note="Router com centenas de modelos; créditos mensais grátis.",
        models=(
            P("meta-llama/Llama-3.3-70B-Instruct", 2),
            P("Qwen/Qwen2.5-72B-Instruct", 2),
        ),
    ),
    Provider(
        slug="pollinations",
        name="Pollinations",
        base_url="https://text.pollinations.ai/openai",
        key_env=("POLLINATIONS_API_KEY", "SA_POLLINATIONS_API_KEY"),
        console="https://pollinations.ai/",
        free_note="SEM CHAVE: funciona direto, ótimo para testar o conselho hoje.",
        requires_key=False,
        models=(
            P("openai", 2, "roteador automático"),
            P("openai-large", 3),
            P("openai-fast", 1),
            P("qwen-coder", 2),
            P("mistral", 2),
        ),
    ),
    Provider(
        slug="ollama",
        name="Ollama (local)",
        base_url="http://localhost:11434/v1",
        key_env=(),
        console="https://ollama.com/download",
        free_note="100% offline e grátis no seu computador. Rode `ollama serve`.",
        requires_key=False,
        models=(
            P("llama3.2", 2),
            P("qwen2.5:7b", 2),
            P("gemma3:4b", 1),
        ),
        hint="Precisa do Ollama rodando localmente.",
    ),
)

PROVIDER_MAP: dict[str, Provider] = {p.slug: p for p in PROVIDERS}

# aliases amigáveis aceitos nas variáveis de ambiente / API
ALIASES = {
    "google": "gemini",
    "google-ai": "gemini",
    "nim": "nvidia",
    "nvidia-nim": "nvidia",
    "or": "openrouter",
    "gh": "github",
    "hf": "huggingface",
    "local": "ollama",
}


def resolve_provider(slug: str) -> Provider | None:
    slug = (slug or "").strip().lower()
    slug = ALIASES.get(slug, slug)
    return PROVIDER_MAP.get(slug)


def default_model(provider: Provider, min_tier: int = 2) -> ModelInfo | None:
    for m in provider.models:
        if m.tier >= min_tier:
            return m
    return provider.models[0] if provider.models else None


def all_models() -> list[tuple[str, ModelInfo]]:
    out: list[tuple[str, ModelInfo]] = []
    for p in PROVIDERS:
        for m in p.models:
            out.append((p.slug, m))
    return out
