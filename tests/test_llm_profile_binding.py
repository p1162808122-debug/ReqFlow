"""Tests verifying task-bound Provider Profiles are never leaked via LLM caching."""

from __future__ import annotations

from app.core import llm as llm_module


def _profile(model: str, base_url: str, api_key: str) -> dict:
    return {
        "model": model,
        "base_url": base_url,
        "api_key": api_key,
    }


def test_get_llm_switches_model_when_active_profile_changes(monkeypatch):
    created: list[dict] = []

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            created.append(kwargs)

    monkeypatch.setattr(llm_module, "ChatOpenAI", FakeChatOpenAI)

    token_a = llm_module.set_active_profile(
        _profile("workbuddy-ai/hy4flash-free", "http://127.0.0.1:3425/v1", "key-a")
    )
    try:
        llm_a = llm_module.get_llm(temperature=0.3)
    finally:
        llm_module.reset_active_profile(token_a)

    token_b = llm_module.set_active_profile(
        _profile("deepseek-flash", "https://api.deepseek.com", "key-b")
    )
    try:
        llm_b = llm_module.get_llm(temperature=0.3)
    finally:
        llm_module.reset_active_profile(token_b)

    assert llm_a is not llm_b
    assert llm_a.kwargs["model"] == "workbuddy-ai/hy4flash-free"
    assert llm_b.kwargs["model"] == "deepseek-flash"
    assert llm_b.kwargs["base_url"] == "https://api.deepseek.com"
    assert len(created) == 2


def test_get_llm_caches_default_instance_without_leaking_to_active_profile(monkeypatch):
    created: list[dict] = []

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            created.append(kwargs)

    monkeypatch.setattr(llm_module, "ChatOpenAI", FakeChatOpenAI)
    llm_module._get_default_llm.cache_clear()
    try:
        default_1 = llm_module.get_llm(temperature=0.3)
        default_2 = llm_module.get_llm(temperature=0.3)
        assert default_1 is default_2

        token = llm_module.set_active_profile(
            _profile("deepseek-flash", "https://api.deepseek.com", "key-b")
        )
        try:
            scoped = llm_module.get_llm(temperature=0.3)
        finally:
            llm_module.reset_active_profile(token)

        assert scoped is not default_1
        assert scoped.kwargs["model"] == "deepseek-flash"
        assert llm_module.get_llm(temperature=0.3) is default_1
        assert len(created) == 2
    finally:
        llm_module._get_default_llm.cache_clear()


def test_get_structured_llm_binds_to_current_active_profile(monkeypatch):
    bound_models: list[str] = []

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            self.model = kwargs["model"]

        def with_structured_output(self, schema, method=None):
            bound_models.append(self.model)
            return {"model": self.model, "schema": schema, "method": method}

    monkeypatch.setattr(llm_module, "ChatOpenAI", FakeChatOpenAI)

    token_a = llm_module.set_active_profile(
        _profile("workbuddy-ai/hy4flash-free", "http://127.0.0.1:3425/v1", "key-a")
    )
    try:
        chain_a = llm_module.get_structured_llm(dict, temperature=0.3)
    finally:
        llm_module.reset_active_profile(token_a)

    token_b = llm_module.set_active_profile(
        _profile("deepseek-flash", "https://api.deepseek.com", "key-b")
    )
    try:
        chain_b = llm_module.get_structured_llm(dict, temperature=0.3)
    finally:
        llm_module.reset_active_profile(token_b)

    assert chain_a["model"] == "workbuddy-ai/hy4flash-free"
    assert chain_b["model"] == "deepseek-flash"
    assert bound_models == ["workbuddy-ai/hy4flash-free", "deepseek-flash"]
