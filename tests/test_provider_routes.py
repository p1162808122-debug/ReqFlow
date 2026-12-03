from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException

from app.api import routes_provider


class _TextResponse:
    content = "OK"


class _ToolResponse:
    tool_calls = [{"name": "confirm_probe", "args": {"ok": True}}]


class _Runnable:
    def __init__(self, response):
        self.response = response

    def invoke(self, _messages):
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class _FakeModel:
    def __init__(self, *, structured=None, tools=None, text=None):
        self.structured = structured or _Runnable(routes_provider._StructuredProbe(status="ok"))
        self.tools = tools or _Runnable(_ToolResponse())
        self.text = text or _Runnable(_TextResponse())

    def invoke(self, messages):
        return self.text.invoke(messages)

    def with_structured_output(self, _schema, *, method):
        assert method == "function_calling"
        return self.structured

    def bind_tools(self, _tools, *, tool_choice):
        assert tool_choice["function"]["name"] == "confirm_probe"
        return self.tools


def test_provider_probe_reports_capabilities_only_after_successful_probes(monkeypatch):
    model = _FakeModel(
        structured=_Runnable(routes_provider._StructuredProbe(status="ok")),
        tools=_Runnable(_ToolResponse()),
    )
    monkeypatch.setattr(routes_provider, "get_llm_for_profile", lambda *_args, **_kwargs: model)
    monkeypatch.setattr(routes_provider, "get_settings", lambda: type("Settings", (), {"structured_output_method": "function_calling"})())

    response = routes_provider._probe_sync(
        routes_provider.ProviderRequest(api_key="test-secret", model="unit-test")
    )

    assert response["capabilities"] == {
        "text_generation": True,
        "structured_output": True,
        "tool_calling": True,
        "embedding": False,
    }
    assert response["probe_errors"] == {}


def test_provider_probe_does_not_claim_unavailable_capabilities(monkeypatch):
    model = _FakeModel(
        structured=_Runnable(RuntimeError("structured format unsupported")),
        tools=_Runnable(type("Response", (), {"tool_calls": []})()),
    )
    monkeypatch.setattr(routes_provider, "get_llm_for_profile", lambda *_args, **_kwargs: model)
    monkeypatch.setattr(routes_provider, "get_settings", lambda: type("Settings", (), {"structured_output_method": "function_calling"})())

    response = routes_provider._probe_sync(
        routes_provider.ProviderRequest(api_key="test-secret", model="unit-test")
    )

    assert response["capabilities"]["text_generation"] is True
    assert response["capabilities"]["structured_output"] is False
    assert response["capabilities"]["tool_calling"] is False
    assert response["probe_errors"]["structured_output"] == "RuntimeError"


@pytest.mark.asyncio
async def test_provider_profile_is_not_saved_without_workflow_capabilities(monkeypatch):
    monkeypatch.setattr(
        routes_provider,
        "_probe",
        AsyncMock(return_value={
            "capabilities": {
                "text_generation": True,
                "structured_output": True,
                "tool_calling": False,
                "embedding": False,
            },
            "probe_errors": {},
        }),
    )
    create_profile = AsyncMock()
    monkeypatch.setattr(routes_provider.repo_provider, "create_profile", create_profile)

    with pytest.raises(HTTPException) as error:
        await routes_provider.create_provider(routes_provider.ProviderRequest(api_key="test-secret"))

    assert error.value.status_code == 422
    assert "tool calling" in error.value.detail
    create_profile.assert_not_awaited()


def test_provider_text_probe_error_does_not_echo_provider_exception(monkeypatch):
    model = _FakeModel(text=_Runnable(RuntimeError("request contained test-secret")))
    monkeypatch.setattr(routes_provider, "get_llm_for_profile", lambda *_args, **_kwargs: model)

    with pytest.raises(HTTPException) as error:
        routes_provider._probe_sync(
            routes_provider.ProviderRequest(api_key="test-secret", model="unit-test")
        )

    assert error.value.status_code == 502
    assert "test-secret" not in error.value.detail


@pytest.mark.asyncio
async def test_list_provider_models_extracts_unique_ids(monkeypatch):
    captured = {}

    class _FakeResponse:
        status_code = 200

        def json(self):
            return {
                "data": [
                    {"id": "workbuddy/deepseek-v4.1-flash"},
                    {"id": "deepseek-chat"},
                    {"id": "deepseek-chat"},
                    {"id": ""},
                ]
            }

    class _FakeClient:
        def __init__(self, *, timeout):
            captured["timeout"] = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, url, *, headers):
            captured["url"] = url
            captured["headers"] = headers
            return _FakeResponse()

    monkeypatch.setattr(routes_provider.httpx, "AsyncClient", _FakeClient)

    result = await routes_provider.list_provider_models(
        routes_provider.ProviderModelsRequest(
            base_url="http://127.0.0.1:3425/v1/",
            api_key="test-secret",
        )
    )

    assert captured["url"] == "http://127.0.0.1:3425/v1/models"
    assert captured["headers"] == {"Authorization": "Bearer test-secret"}
    assert result == {
        "base_url": "http://127.0.0.1:3425/v1",
        "models": ["workbuddy/deepseek-v4.1-flash", "deepseek-chat"],
    }


@pytest.mark.asyncio
async def test_list_provider_models_rejects_invalid_scheme_or_leaked_secret(monkeypatch):
    with pytest.raises(HTTPException) as scheme_error:
        await routes_provider.list_provider_models(
            routes_provider.ProviderModelsRequest(
                base_url="ftp://example.com/v1",
                api_key="test-secret",
            )
        )
    assert scheme_error.value.status_code == 400

    class _ErrorClient:
        def __init__(self, *, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, _url, *, headers):
            raise httpx.ConnectError("connection failed for test-secret")

    monkeypatch.setattr(routes_provider.httpx, "AsyncClient", _ErrorClient)

    with pytest.raises(HTTPException) as network_error:
        await routes_provider.list_provider_models(
            routes_provider.ProviderModelsRequest(
                base_url="https://api.deepseek.com",
                api_key="test-secret",
            )
        )

    assert network_error.value.status_code == 502
    assert "test-secret" not in network_error.value.detail


@pytest.mark.asyncio
async def test_list_provider_models_can_reuse_saved_profile(monkeypatch):
    monkeypatch.setattr(
        routes_provider.repo_provider,
        "get_profile",
        AsyncMock(return_value={
            "profile_id": "prof-1",
            "base_url": "https://api.deepseek.com",
            "api_key": "stored-secret",
        }),
    )
    fetch_mock = AsyncMock(return_value=["deepseek-chat", "deepseek-reasoner"])
    monkeypatch.setattr(routes_provider, "_fetch_models_list", fetch_mock)

    result = await routes_provider.list_provider_models(
        routes_provider.ProviderModelsRequest(profile_id="prof-1")
    )

    fetch_mock.assert_awaited_once_with("https://api.deepseek.com/models", "stored-secret")
    assert result == {
        "base_url": "https://api.deepseek.com",
        "models": ["deepseek-chat", "deepseek-reasoner"],
    }
