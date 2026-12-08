"""LLM 模型接入层 —— 统一管理 ChatOpenAI 实例。

适配 langchain-openai >= 1.1。
"""

from __future__ import annotations

from functools import lru_cache
from contextvars import ContextVar

from langchain_openai import ChatOpenAI

from app.core.config import get_settings


# Copied into the worker thread by asyncio.to_thread.  This keeps the
# existing agent APIs unchanged while binding every node in one task to the
# task's Provider Profile.
_active_profile: ContextVar[dict | None] = ContextVar("active_provider_profile", default=None)


def set_active_profile(profile: dict | None):
    return _active_profile.set(profile)


def reset_active_profile(token) -> None:
    _active_profile.reset(token)


def _profile_or_none() -> dict | None:
    return _active_profile.get()


def _resolve_reasoning_effort(profile: dict | None = None) -> str | None:
    """Resolve optional reasoning_effort, returning None when unset."""
    raw = (
        profile.get("reasoning_effort")
        if profile is not None and "reasoning_effort" in profile
        else get_settings().openai_reasoning_effort
    )
    effort = str(raw).strip() if raw is not None else ""
    return effort or None


def _build_chat_openai(
    *,
    model: str,
    api_key: str,
    base_url: str,
    temperature: float,
    timeout: float,
    max_tokens: int,
    reasoning_effort: str | None = None,
    extra_body: dict | None = None,
) -> ChatOpenAI:
    """Construct a ChatOpenAI instance with unified token budget and reasoning defaults."""
    kwargs: dict = {
        "model": model,
        "api_key": api_key,
        "base_url": base_url,
        "temperature": temperature,
        "timeout": timeout,
        "max_retries": 2,
        "max_tokens": max_tokens,
    }
    if reasoning_effort is not None:
        kwargs["reasoning_effort"] = reasoning_effort
    if extra_body is not None:
        kwargs["extra_body"] = extra_body
    return ChatOpenAI(**kwargs)


def get_llm_for_profile(
    profile: dict,
    *,
    temperature: float = 0.3,
    timeout_seconds: float | None = None,
) -> ChatOpenAI:
    """Build a non-cached model instance bound to a task Provider Profile."""
    settings = get_settings()
    raw_max_tokens = profile.get("max_tokens")
    max_tokens = int(raw_max_tokens) if raw_max_tokens is not None else settings.openai_max_tokens
    return _build_chat_openai(
        model=profile["model"],
        api_key=profile["api_key"],
        base_url=profile["base_url"],
        temperature=temperature,
        timeout=timeout_seconds if timeout_seconds is not None else settings.openai_timeout_seconds,
        max_tokens=max_tokens,
        reasoning_effort=_resolve_reasoning_effort(profile),
    )


def _dashscope_extra_body() -> dict | None:
    settings = get_settings()
    base_url = settings.openai_api_base.lower()
    model_name = settings.openai_model_name.lower()
    thinking_model_prefixes = ("qwen3", "glm-5")
    if "dashscope" in base_url and model_name.startswith(thinking_model_prefixes):
        return {"enable_thinking": False}
    return None


@lru_cache()
def _get_default_llm(temperature: float = 0.3) -> ChatOpenAI:
    settings = get_settings()
    return _build_chat_openai(
        model=settings.openai_model_name,
        api_key=settings.openai_api_key,
        base_url=settings.openai_api_base,
        temperature=temperature,
        timeout=settings.openai_timeout_seconds,
        max_tokens=settings.openai_max_tokens,
        reasoning_effort=_resolve_reasoning_effort(),
        extra_body=_dashscope_extra_body(),
    )


def get_llm(temperature: float = 0.3) -> ChatOpenAI:
    """获取当前任务绑定的或默认的 LLM 实例。"""
    profile = _profile_or_none()
    if profile:
        return get_llm_for_profile(profile, temperature=temperature)
    return _get_default_llm(temperature)


def get_creative_llm() -> ChatOpenAI:
    """获取用于创意/方案生成的高 temperature LLM。"""
    return get_llm(temperature=0.7)


def get_structured_llm(schema, *, temperature: float = 0.3, method: str | None = None):
    """获取带有结构化输出的 LLM 实例。

    使用 with_structured_output 将 LLM 绑定到 Pydantic Schema，
    返回值将直接是 Pydantic 模型实例。
    """
    llm = get_llm(temperature)
    settings = get_settings()
    structured_method = method or settings.structured_output_method
    # DeepSeek's OpenAI-compatible endpoint is more reliable for large
    # nested documents in JSON mode than function-calling. Small planner
    # outputs may work with either mode, but engineer designs can exceed the
    # tool-call argument envelope and produce an empty tool call.
    return llm.with_structured_output(schema, method=structured_method)


def get_llm_with_tools(tools: list, *, temperature: float = 0.3) -> ChatOpenAI:
    """获取绑定工具的 LLM 实例，供 tool calling 循环使用。

    qwen-max 通过 DashScope OpenAI 兼容接口支持 function calling，
    格式与 OpenAI 一致，bind_tools() 可直接使用。
    每次调用返回新的绑定实例（bind_tools 不可缓存，因为 tools 列表可变），
    但底层 ChatOpenAI 实例复用 get_llm() 的 lru_cache。
    """
    return get_llm(temperature).bind_tools(tools)
