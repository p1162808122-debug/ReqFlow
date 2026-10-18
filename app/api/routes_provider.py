from __future__ import annotations

import asyncio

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
