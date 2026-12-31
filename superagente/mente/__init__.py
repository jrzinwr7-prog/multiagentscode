"""
Mente do SuperAgente 2 — o conselho.

Módulos:
  db        banco (Mnemos): sessões, claims, conflitos, memória, eventos
  nomos     Constituição + cartuchos (o "super skill" de todo agente)
  envelope  formato de resposta obrigatório (JSON) e seu parser tolerante
  auth      Porteiro: senha, token, 2FA, rate limit
  budget    orçamento de tempo/tokens/chamadas por fase
  conselho  motor das 7 fases
  tribunal  detecção de contradição + julgamento em 3 papéis
  scout     caçador/auditor de plugins (jaula Docker)
  vigia     memória de longo prazo, promoção, regressão, manutenção
  jobs      fila de trabalhos + barramento de eventos (SSE)
  bench     tarefas fixas para medir se o conselho melhora
  demo_v2   respostas simuladas (modo sem chaves / ensaio)
  api       servidor HTTP + interface
"""
__version__ = "2.0.0-dev"

__all__ = [
    "db",
    "nomos",
    "envelope",
    "auth",
    "budget",
    "conselho",
    "tribunal",
    "scout",
    "vigia",
    "jobs",
    "bench",
    "demo_v2",
    "api",
]
