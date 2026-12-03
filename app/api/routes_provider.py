from __future__ import annotations

import asyncio

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from langchain_core.messages import HumanMessage

from app.core.config import get_settings
from app.core.llm import get_llm_for_profile
from app.storage import repo_provider

router = APIRouter(prefix="/providers", tags=["providers"])


class ProviderRequest(BaseModel):
    provider: str = "deepseek"
    base_url: str = Field("https://api.deepseek.com", min_length=1)
    model: str = Field("deepseek-chat", min_length=1)
    api_key: str = Field(..., min_length=1)


class ProviderModelsRequest(BaseModel):
    base_url: str = Field("", max_length=500)
    api_key: str = ""
    profile_id: str | None = None


def _normalize_models_url(base_url: str) -> tuple[str, str]:
    cleaned = base_url.strip().rstrip("/")
    if not cleaned.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Base URL must start with http:// or https://")
    models_url = cleaned if cleaned.endswith("/models") else f"{cleaned}/models"
    return cleaned, models_url


def _extract_model_ids(payload: object) -> list[str]:
    raw_items = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        return []
    seen: set[str] = set()
    models: list[str] = []
    for item in raw_items:
        model_id = item.get("id") if isinstance(item, dict) else item
        if isinstance(model_id, str):
            trimmed = model_id.strip()
            if trimmed and trimmed not in seen:
                seen.add(trimmed)
                models.append(trimmed)
    return models


async def _fetch_models_list(models_url: str, api_key: str) -> list[str]:
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(models_url, headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to query provider models ({type(exc).__name__})",
        ) from exc

    if response.status_code in {401, 403}:
        raise HTTPException(
            status_code=502,
            detail=f"Provider rejected credentials (HTTP {response.status_code})",
        )
    if response.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"Provider models endpoint unavailable (HTTP {response.status_code})",
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Provider returned invalid JSON for models list") from exc

    return _extract_model_ids(payload)


class _StructuredProbe(BaseModel):
    status: str


def _probe_sync(req: ProviderRequest) -> dict:
    profile = {"base_url": req.base_url, "model": req.model, "api_key": req.api_key}
    try:
        llm = get_llm_for_profile(profile, temperature=0, timeout_seconds=20)
        response = llm.invoke([HumanMessage(content="Reply with exactly OK")])
        if not response or not response.content:
            raise ValueError("The provider returned an empty response")
    except Exception as exc:
        # Do not echo raw provider exceptions: SDK errors can include request
        # headers or other credentials in their diagnostic string.
        raise HTTPException(status_code=502, detail=f"Provider text probe failed ({type(exc).__name__})") from exc

    capabilities = {
        "text_generation": True,
        "structured_output": False,
        "tool_calling": False,
        "embedding": False,
    }
    probe_errors: dict[str, str] = {}

    try:
        method = get_settings().structured_output_method
        structured = llm.with_structured_output(_StructuredProbe, method=method).invoke(
            [HumanMessage(content='Return the JSON object {"status":"ok"}.')]
        )
        capabilities["structured_output"] = (
            structured.status == "ok" if isinstance(structured, _StructuredProbe)
            else isinstance(structured, dict) and structured.get("status") == "ok"
        )
        if not capabilities["structured_output"]:
            probe_errors["structured_output"] = "Unexpected response shape"
    except Exception as exc:
        probe_errors["structured_output"] = type(exc).__name__

    try:
        tool = {
            "type": "function",
            "function": {
                "name": "confirm_probe",
                "description": "Confirm that this model can call a tool.",
                "parameters": {
                    "type": "object",
                    "properties": {"ok": {"type": "boolean"}},
                    "required": ["ok"],
                    "additionalProperties": False,
                },
            },
        }
        response = llm.bind_tools(
            [tool],
            tool_choice={"type": "function", "function": {"name": "confirm_probe"}},
        ).invoke([HumanMessage(content="Call confirm_probe with ok=true.")])
        capabilities["tool_calling"] = any(
            item.get("name") == "confirm_probe" for item in (getattr(response, "tool_calls", None) or [])
        )
        if not capabilities["tool_calling"]:
            probe_errors["tool_calling"] = "The model did not return the requested tool call"
    except Exception as exc:
        probe_errors["tool_calling"] = type(exc).__name__

    return {"capabilities": capabilities, "probe_errors": probe_errors}


async def _probe(req: ProviderRequest) -> dict:
    return await asyncio.to_thread(_probe_sync, req)


@router.post("/models")
async def list_provider_models(req: ProviderModelsRequest):
    base_url = req.base_url.strip()
    api_key = req.api_key.strip()
    if req.profile_id:
        profile = await repo_provider.get_profile(req.profile_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="Provider profile not found")
        if not base_url:
            base_url = str(profile["base_url"])
        if not api_key:
            api_key = str(profile["api_key"])
    if not base_url:
        raise HTTPException(status_code=400, detail="Base URL is required")
    if not api_key:
        raise HTTPException(status_code=400, detail="API key is required")

    normalized_base, models_url = _normalize_models_url(base_url)
    models = await _fetch_models_list(models_url, api_key)
    return {"base_url": normalized_base, "models": models}


@router.post("/test")
async def test_provider(req: ProviderRequest):
    probe = await _probe(req)
    return {"provider": req.provider, "base_url": req.base_url, "model": req.model, **probe}


@router.post("")
async def create_provider(req: ProviderRequest):
    probe = await _probe(req)
    required = ("structured_output", "tool_calling")
    missing = [name for name in required if not probe["capabilities"][name]]
    if missing:
        labels = {"structured_output": "structured output", "tool_calling": "tool calling"}
        raise HTTPException(
            status_code=422,
            detail="This model is missing required capabilities: " + ", ".join(labels[name] for name in missing),
        )
    return await repo_provider.create_profile(
        req.provider,
        req.base_url,
        req.model,
        req.api_key,
        probe["capabilities"],
    )


@router.get("")
async def list_providers():
    return await repo_provider.list_profiles()


@router.delete("/{profile_id}")
async def delete_provider(profile_id: str):
    deleted = await repo_provider.delete_profile(profile_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Provider profile not found")
    return {"profile_id": profile_id, "deleted": True}
