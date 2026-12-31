"""
SuperAgente — conselho de IAs gratuitas.

Várias APIs de IA (Groq, Gemini, NVIDIA, Cerebras, OpenRouter…) trabalhando
juntas: planejam, dividem a tarefa, executam em paralelo, revisam umas às
outras, debatem e entregam uma resposta única.
"""

__version__ = "1.0.0"

from .config import SETTINGS  # noqa: F401
from .models import DEPTHS, AgentSpec, RunOptions, RunState  # noqa: F401

__all__ = ["SETTINGS", "DEPTHS", "AgentSpec", "RunOptions", "RunState", "__version__"]
