"""Bounded structured-output repair for model generated schemas."""

from __future__ import annotations

from typing import Any

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage
from pydantic import ValidationError

from app.core.logger import logger


def invoke_structured_with_repair(
    chain: Any,
    messages: list,
    *,
    schema_name: str,
    max_repair_attempts: int = 2,
) -> Any:
    """Invoke a structured model and retry only schema or parsing failures."""
    repairs = 0
    while True:
        try:
            result = chain.invoke(messages)
            if result is None:
                raise OutputParserException(
                    f"{schema_name}: model returned no structured output (empty tool call or unparseable content)"
                )
            return result
        except (OutputParserException, ValidationError) as exc:
            if repairs >= max(0, max_repair_attempts):
                raise
            repairs += 1
            messages.append(HumanMessage(content=(
                f"上一次输出未通过 {schema_name} 的结构校验。请修复以下问题，重新输出完整对象；"
                "保留有效内容，只修改不符合 Schema 的字段。\n"
                f"校验错误：\n{_validation_details(exc)}"
            )))
            logger.warning(
                "Structured output failed validation; requesting bounded repair",
                extra={"node": schema_name, "repair_attempt": repairs},
            )


def _validation_details(exc: Exception) -> str:
    details = str(exc)
    if "Got:" in details:
        details = details.rsplit("Got:", 1)[-1]
    if "For troubleshooting" in details:
        details = details.split("For troubleshooting", 1)[0]
    return details.strip()[-1600:] or type(exc).__name__
