"""Fixtures compartilhadas."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from superagente.catalog import PROVIDERS, PROVIDER_MAP, ModelInfo, Provider  # noqa: E402

FAKE = Provider(
    slug="fake",
    name="FakeAI",
    base_url="",  # preenchido pela fixture
    key_env=("FAKE_API_KEY",),
    free_note="provedor de teste",
    models=(ModelInfo("fake-a", 3), ModelInfo("fake-b", 2)),
)


@pytest.fixture()
def fake_server(monkeypatch):
    from fake_provider import FakeServer

    server = FakeServer().start()
    provider = Provider(
        slug="fake",
        name="FakeAI",
        base_url=server.base_url,
        key_env=("FAKE_API_KEY",),
        free_note="provedor de teste",
        models=(ModelInfo("fake-a", 3), ModelInfo("fake-b", 2), ModelInfo("fake-c", 2)),
    )
    monkeypatch.setitem(PROVIDER_MAP, "fake", provider)
    monkeypatch.setattr("superagente.catalog.PROVIDERS", PROVIDERS + (provider,))
    monkeypatch.setenv("FAKE_API_KEY", "fake-key-123456")
    yield server
    server.stop()


@pytest.fixture()
def settings():
    from superagente.config import Settings

    return Settings(
        demo="off",
        timeout=20.0,
        research_timeout=3.0,
        research=False,
        max_tokens=400,
        concurrency=4,
        default_agents=2,
    )


# ---------------------------------------------------------------- v2
# Dados da v2 (banco, snapshots, plugins) em pasta temporária: nada cai no repo.
import tempfile as _tempfile  # noqa: E402

os.environ.setdefault("SA_DATA_DIR", _tempfile.mkdtemp(prefix="sa2test-"))
os.environ.setdefault("SA_DEMO", "on")
