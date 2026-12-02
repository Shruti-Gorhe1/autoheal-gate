from __future__ import annotations

import httpx
import pytest

from app.agents.llm_engine import LLMEngine
from app.config import settings


def _tags_response(models):
    return httpx.Response(
        200,
        json={"models": [{"name": name} for name in models]},
        request=httpx.Request("GET", "http://localhost:11434/api/tags"),
    )


def test_ollama_reachable_but_model_missing(monkeypatch):
    monkeypatch.setattr(settings, "llm_model", "llama3.2")
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **k: _tags_response(["qwen2.5:latest"]),
    )

    engine = LLMEngine()
    assert engine.available() is False
    assert "Model is not installed" in (engine._last_error or "")
    description = engine.describe()
    assert description["reachable"] is True
    assert description["model_available"] is False


def test_ollama_configured_model_is_available(monkeypatch):
    monkeypatch.setattr(settings, "llm_model", "llama3.2")
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **k: _tags_response(["llama3.2:latest"]),
    )

    engine = LLMEngine()
    assert engine.available() is True
    assert engine.describe()["model_available"] is True


def test_ollama_unreachable(monkeypatch):
    def unreachable(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", unreachable)

    engine = LLMEngine()
    assert engine.available() is False
    description = engine.describe()
    assert description["reachable"] is False
    assert description["model_available"] is False
