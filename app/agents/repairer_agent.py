"""Repairer Agent — 定向增量修复 Reviewer 指出的具体问题与覆盖缺口。

与 Engineer 完整重做不同，Repairer 仅针对 missing_api / missing_db、
Reviewer 评审意见（字段/枚举/端点/表结构缺陷）以及人工驳回意见，
执行局部 upsert / remove 修补，保留其余已有设计不变。
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.llm import get_structured_llm
from app.core.logger import logger
from app.graph.state import AgentState
from app.harness.coverage import missing_feature_mappings
from app.harness.structured import invoke_structured_with_repair
from app.harness.validation import repair_until_valid, validate_engineer
from app.memory.short_term import add_entry
from app.schemas.design import APIEndpoint, DBTable

REPAIRER_SYSTEM = """你是一名精准修复工程师。现有技术设计已有完整骨架，请仅做**局部定向修补**，不要推倒重写。

你的任务：针对评审意见、人工驳回意见和缺失映射，输出需要新增、覆盖更新或删除的 API 端点和 DB 表；没有问题的表和端点不要输出。

要求：
1. 若修复已有 DB 表（如补列、修改枚举/类型），在 upsert_tables 中给出该表的完整新定义（保留原有的 id、created_at 列与 related_feature_ids）。
2. 若修复已有 API 端点（如修改 request_body/response_body、auth_required 或描述），在 upsert_endpoints 中给出该端点的完整新定义（保持 method+path 匹配，并保留 related_feature_ids）。
3. 若需补充缺失模块，生成语义明确的 RESTful 端点和业务表，并填入正确的 PRD feature_id 到 related_feature_ids。
4. 若评审指出存在冗余或占位表/占位端点（如 feature_*_records、/feature-modules/*/actions），将其名称填入 remove_table_names 或 remove_endpoints（格式 'METHOD /path'）。
5. 不要改变 db_schema.database_type，保持已有枚举和数据类型一致。

只输出符合 JSON Schema 的 JSON（不要输出解释性文本或 markdown）：
{
  "upsert_endpoints": [...],
  "upsert_tables": [...],
  "remove_endpoints": [],
  "remove_table_names": []
}"""


class RepairOutput(BaseModel):
    """Repairer 定向增量修补输出 — 仅包含变更或删除的端点与 DB 表。"""

    upsert_endpoints: list[APIEndpoint] = Field(default_factory=list)
    upsert_tables: list[DBTable] = Field(default_factory=list)
    remove_endpoints: list[str] = Field(default_factory=list)
    remove_table_names: list[str] = Field(default_factory=list)


def _extract_engineer_issues(review_result: dict[str, Any]) -> list[dict[str, Any]]:
    """Collect Engineer-relevant issues ordered by severity."""
    severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    reflow_target = str(
        getattr(review_result.get("reflow_target"), "value", review_result.get("reflow_target") or "")
    ).lower()
    collected: list[dict[str, Any]] = []
    for issue in review_result.get("issues") or []:
        if not isinstance(issue, dict):
            continue
        target = str(getattr(issue.get("target"), "value", issue.get("target") or "")).lower()
        severity = str(issue.get("severity") or "medium").lower()
        if target == "engineer" or (reflow_target == "engineer" and target == "none"):
            collected.append(issue)
    collected.sort(key=lambda item: severity_rank.get(str(item.get("severity") or "").lower(), 4))
    return collected


def repairer_node(state: AgentState) -> dict:
    """Repairer 节点：基于评审问题、人工反馈与覆盖缺口做局部精准修补。"""
    logger.info("Repairer Agent 开始执行", extra={"node": "repairer"})

    prd_doc = state.get("prd_doc", {})
    design = state.get("technical_design", {})
    review_result = state.get("review_result") or {}
    human_feedback = str(state.get("human_feedback") or "").strip() if (
        state.get("human_approved") is False or state.get("steer_instructions")
    ) else ""

    missing = missing_feature_mappings(prd_doc, design)
    engineer_issues = _extract_engineer_issues(review_result)

    if not missing["api"] and not missing["db"] and not engineer_issues and not human_feedback:
        logger.info("Repairer: 无覆盖缺口与待修评审问题，跳过修复")
        return {
            "repair_attempted": True,
            "current_node": "repairer",
            "execution_logs": [{
                "node": "repairer",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "action": "no_gaps_found",
            }],
        }

    review_suggestions = review_result.get("suggestions") or []
    issue_lines: list[str] = []
    for issue in engineer_issues[:10]:
        desc = str(issue.get("description") or "").strip()
        sugg = str(issue.get("suggestion") or "").strip()
        body = f"{desc} -> 建议: {sugg}" if desc and sugg else (desc or sugg)
        issue_lines.append(f"- [{issue.get('severity', 'medium')}] {body}")
    for suggestion in review_suggestions[:3]:
        if str(suggestion).strip():
            issue_lines.append(f"- [总体建议] {str(suggestion).strip()}")

    feature_catalog = [
        {
            "feature_id": m.get("feature_id"),
            "name": m.get("name"),
            "description": str(m.get("description") or "")[:160],
        }
        for m in (prd_doc.get("feature_modules") or [])
        if isinstance(m, dict)
    ]
    existing_summary = _summarize_existing(design)

    prompt_parts = [
        f"## PRD 功能模块（含 feature_id）\n{json.dumps(feature_catalog, ensure_ascii=False, indent=2)[:2500]}",
        f"## 当前技术设计详情（仅修补有问题的部分，其余保持原样）\n{existing_summary}",
    ]
    if missing["api"]:
        prompt_parts.append(f"## 缺少 API 映射的功能模块\n{', '.join(missing['api'])}")
    if missing["db"]:
        prompt_parts.append(f"## 缺少 DB 映射的功能模块\n{', '.join(missing['db'])}")
    if issue_lines:
        prompt_parts.append(f"## Reviewer 评审问题清单（请逐项修复）\n" + "\n".join(issue_lines))
    if human_feedback:
        prompt_parts.append(f"## 人工反馈/驳回意见（优先修复）\n{human_feedback}")
    prompt_parts.append("请输出增量修补 JSON（仅包含 upsert_endpoints、upsert_tables、remove_endpoints、remove_table_names）。")
    prompt = "\n\n".join(prompt_parts)

    settings = get_settings()
    structured_llm = get_structured_llm(RepairOutput, method="json_mode", temperature=0.2)
    messages = [
        SystemMessage(content=REPAIRER_SYSTEM),
        HumanMessage(content=prompt),
    ]

    try:
        result: RepairOutput = invoke_structured_with_repair(
            structured_llm,
            messages,
            schema_name="RepairOutput",
            max_repair_attempts=settings.node_repair_attempts,
        )
        required_ids = [
            str(m.get("feature_id"))
            for m in (prd_doc.get("feature_modules") or [])
            if isinstance(m, dict) and m.get("feature_id")
        ]

        def validate_patch(candidate: RepairOutput):
            patched_candidate = _merge_repairs(design, candidate.model_dump())
            return validate_engineer(patched_candidate, prd_doc, required_ids)

        def repair_patch(errors: list[str]) -> RepairOutput:
            messages.append(HumanMessage(content=(
                "局部修补合并后未能通过技术校验，请修正以下问题后重新输出修补 JSON：\n"
                + "\n".join(f"- {err}" for err in errors)
            )))
            return invoke_structured_with_repair(
                structured_llm,
                messages,
                schema_name="RepairOutput",
                max_repair_attempts=settings.node_repair_attempts,
            )

        result, report, _ = repair_until_valid(
            result,
            validate_patch,
            repair_patch,
            max_attempts=min(1, settings.node_repair_attempts),
        )
        if not report.passed:
            logger.warning(
                "Repairer 修补校验未通过，保留原设计避免破坏",
                extra={"errors": report.errors[:5]},
            )
            return {
                "repair_attempted": True,
                "current_node": "repairer",
                "execution_logs": [{
                    "node": "repairer",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "action": "validation_rejected",
                    "errors": report.errors[:5],
                }],
            }
        repair_json = result.model_dump()
    except Exception as exc:
        logger.warning("Repairer LLM 调用失败，跳过修复", extra={"error": str(exc)[:200]})
        return {
            "repair_attempted": True,
            "current_node": "repairer",
            "execution_logs": [{
                "node": "repairer",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "action": "llm_failed",
                "error": str(exc)[:200],
            }],
        }

    patched = _merge_repairs(design, repair_json)

    upserted_api = len(repair_json.get("upsert_endpoints") or [])
    upserted_tables = len(repair_json.get("upsert_tables") or [])
    removed_api = len(repair_json.get("remove_endpoints") or [])
    removed_tables = len(repair_json.get("remove_table_names") or [])

    if upserted_api + upserted_tables + removed_api + removed_tables == 0:
        logger.info("Repairer 未产出有效变更，保留原设计")
        return {
            "repair_attempted": True,
            "current_node": "repairer",
            "execution_logs": [{
                "node": "repairer",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "action": "no_changes",
            }],
        }

    logger.info(
        "Repairer Agent 执行完成",
        extra={
            "node": "repairer",
            "upserted_api": upserted_api,
            "upserted_tables": upserted_tables,
            "removed_api": removed_api,
            "removed_tables": removed_tables,
        },
    )

    task_mem = add_entry(
        state, "repairer",
        summary=f"定向修补：更新/新增 {upserted_api} 个 API、{upserted_tables} 张 DB 表，移除 {removed_api} 端点/{removed_tables} 表",
        key_decisions=[
            f"处理评审问题数={len(engineer_issues)}",
            f"缺失 API={', '.join(missing['api'][:5]) or '无'}",
            f"缺失 DB={', '.join(missing['db'][:5]) or '无'}",
        ],
        metrics={
            "upserted_api": upserted_api,
            "upserted_tables": upserted_tables,
            "removed_api": removed_api,
            "removed_tables": removed_tables,
        },
    )

    return {
        "technical_design": patched,
        "repair_attempted": True,
        "current_node": "repairer",
        **task_mem,
        "execution_logs": [{
            "node": "repairer",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "action": "repaired",
            "new_api_endpoints": upserted_api,
            "new_db_tables": upserted_tables,
            "removed_api_endpoints": removed_api,
            "removed_db_tables": removed_tables,
        }],
    }


def _summarize_existing(design: dict) -> str:
    """Build a compact structured view of existing tables and APIs for surgical repair."""
    db_schema = design.get("db_schema") or {}
    tables_summary = [
        {
            "table_name": tbl.get("table_name"),
            "columns": [
                {k: c.get(k) for k in ("name", "type", "nullable", "description") if k in c}
                for c in (tbl.get("columns") or [])
                if isinstance(c, dict)
            ],
            "related_feature_ids": tbl.get("related_feature_ids") or [],
        }
        for tbl in (db_schema.get("tables") or [])
        if isinstance(tbl, dict)
    ]
    endpoints_summary = [
        {
            "method": ep.get("method"),
            "path": ep.get("path"),
            "description": str(ep.get("description") or "")[:140],
            "request_body": ep.get("request_body"),
            "response_body": ep.get("response_body"),
            "auth_required": ep.get("auth_required", True),
            "related_feature_ids": ep.get("related_feature_ids") or [],
        }
        for ep in (design.get("api_endpoints") or [])
        if isinstance(ep, dict)
    ]
    services_summary = [s.get("name", "") for s in (design.get("services") or []) if isinstance(s, dict)]
    payload = {
        "architecture_style": design.get("architecture_style", ""),
        "database_type": db_schema.get("database_type", "PostgreSQL"),
        "services": services_summary,
        "tables": tables_summary,
        "api_endpoints": endpoints_summary,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if len(text) > 7000:
        return text[:7000] + "\n...[truncated]"
    return text


def _endpoint_key(endpoint: dict[str, Any]) -> tuple[str, str]:
    return (
        str(endpoint.get("method") or "").strip().upper(),
        str(endpoint.get("path") or "").strip(),
    )


def _merge_repairs(design: dict, repair: dict) -> dict:
    """Apply surgical upserts and removals while preserving untouched design parts."""
    patched = deepcopy(design)
    patched.setdefault("api_endpoints", [])
    patched.setdefault("db_schema", {})
    patched["db_schema"].setdefault("tables", [])

    remove_tables = {str(name).strip().casefold() for name in (repair.get("remove_table_names") or []) if str(name).strip()}
    if remove_tables:
        patched["db_schema"]["tables"] = [
            tbl for tbl in patched["db_schema"]["tables"]
            if str(tbl.get("table_name") or "").strip().casefold() not in remove_tables
        ]

    tables_by_name = {
        str(tbl.get("table_name") or "").strip().casefold(): idx
        for idx, tbl in enumerate(patched["db_schema"]["tables"])
    }
    for table in repair.get("upsert_tables") or repair.get("db_tables") or []:
        if not isinstance(table, dict):
            continue
        key = str(table.get("table_name") or "").strip().casefold()
        if not key:
            continue
        if key in tables_by_name:
            idx = tables_by_name[key]
            existing = patched["db_schema"]["tables"][idx]
            merged_table = dict(table)
            if not merged_table.get("related_feature_ids") and existing.get("related_feature_ids"):
                merged_table["related_feature_ids"] = list(existing["related_feature_ids"])
            patched["db_schema"]["tables"][idx] = merged_table
        else:
            tables_by_name[key] = len(patched["db_schema"]["tables"])
            patched["db_schema"]["tables"].append(table)

    remove_ep_tokens = {str(item).strip().casefold() for item in (repair.get("remove_endpoints") or []) if str(item).strip()}
    if remove_ep_tokens:
        kept_endpoints = []
        for ep in patched["api_endpoints"]:
            method, path = _endpoint_key(ep)
            signature = f"{method} {path}".casefold()
            if signature in remove_ep_tokens or path.casefold() in remove_ep_tokens:
                continue
            kept_endpoints.append(ep)
        patched["api_endpoints"] = kept_endpoints

    ep_by_key = {
        _endpoint_key(ep): idx
        for idx, ep in enumerate(patched["api_endpoints"])
    }
    for ep in repair.get("upsert_endpoints") or repair.get("api_endpoints") or []:
        if not isinstance(ep, dict):
            continue
        key = _endpoint_key(ep)
        if not key[0] or not key[1]:
            continue
        if key in ep_by_key:
            idx = ep_by_key[key]
            existing = patched["api_endpoints"][idx]
            merged_ep = dict(ep)
            if not merged_ep.get("related_feature_ids") and existing.get("related_feature_ids"):
                merged_ep["related_feature_ids"] = list(existing["related_feature_ids"])
            patched["api_endpoints"][idx] = merged_ep
        else:
            ep_by_key[key] = len(patched["api_endpoints"])
            patched["api_endpoints"].append(ep)

    return patched
