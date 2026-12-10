"""Engineer Agent —— 生成技术设计、DB Schema、API 与代码骨架。

基于 PRD 文档和需求澄清结果，产出完整的技术设计方案。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, Field

from app.core.llm import get_llm_with_tools, get_structured_llm
from app.core.logger import logger
from app.core.config import get_settings
from app.core.prompts import (
    ENGINEER_STAGE1_INSTRUCTION,
    ENGINEER_STAGE2_INSTRUCTION,
    ENGINEER_SYSTEM_PROMPT,
    ENGINEER_USER_PROMPT,
)
from app.graph.state import AgentState
from app.memory.short_term import add_entry, format_for_prompt
from app.memory.few_shot import build_few_shot_for_task
from app.memory.self_refine import build_refined_feedback, engineer_self_critique
from app.schemas.design import (
    APIEndpoint,
    CodeScaffold,
    DBSchema,
    ServiceComponent,
    TechRisk,
    TechnicalDesign,
)
from app.tools.agent_tools import ENGINEER_PREP_TOOLS
from app.storage.repo_memory import search_memory_sync
from app.harness.coverage import (
    missing_feature_mappings,
    normalize_client_only_design,
    score_api_feature_coverage,
    score_db_feature_coverage,
    score_prd_tech_coverage,
)
from app.harness.validation import repair_until_valid, validate_engineer
from app.harness.structured import invoke_structured_with_repair


class _ArchitectureDataDesign(BaseModel):
    """Engineer 阶段 1 输出：架构、服务边界与数据库设计。"""

    architecture_overview: str = Field(..., description="架构概述")
    architecture_style: str = Field("", description="架构风格（微服务 / 单体 / Serverless 等）")
    services: list[ServiceComponent] = Field(default_factory=list, description="服务组件列表")
    db_schema: DBSchema = Field(default_factory=DBSchema, description="数据库设计")


class _ApiDeliveryDesign(BaseModel):
    """Engineer 阶段 2 输出：API 端点、技术风险与代码骨架。"""

    api_endpoints: list[APIEndpoint] = Field(default_factory=list, description="API 端点列表")
    tech_risks: list[TechRisk] = Field(default_factory=list, description="技术风险列表")
    code_scaffold: CodeScaffold = Field(default_factory=CodeScaffold, description="代码骨架建议")


def _format_review_feedback(review_result: dict | None, max_chars: int = 3000) -> str:
    """Format Engineer-targeted review feedback ordered by severity within a char cap."""
    if not review_result or review_result.get("passed", False):
        return ""

    suggestions = [
        f"- {str(s).strip()[:200]}"
        for s in (review_result.get("suggestions") or [])[:3]
        if str(s).strip()
    ]
    severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    engineer_issues = [
        i for i in (review_result.get("issues") or [])
        if isinstance(i, dict)
        and str(getattr(i.get("target"), "value", i.get("target") or "")).lower() == "engineer"
    ]
    engineer_issues.sort(
        key=lambda item: severity_rank.get(str(item.get("severity") or "").lower(), 4)
    )
    issue_lines = []
    for issue in engineer_issues:
        desc = str(issue.get("description") or "").strip()
        sugg = str(issue.get("suggestion") or "").strip()
        body = f"{desc}: {sugg}" if desc and sugg else (desc or sugg)
        issue_lines.append(f"- [{issue.get('severity', 'medium')}] {body}")

    all_lines = [*suggestions, *issue_lines]
    if not all_lines:
        return ""

    header = "评审修订建议："
    selected: list[str] = [header]
    used = len(header)
    reserve_notice = 32
    for idx, line in enumerate(all_lines):
        if idx == 0 and len(line) > max_chars - used - reserve_notice - 1:
            line = line[: max(80, max_chars - used - reserve_notice - 4)] + "..."
        budget = max_chars - (reserve_notice if idx < len(all_lines) - 1 else 0)
        if used + 1 + len(line) > budget:
            remaining = len(all_lines) - idx
            selected.append(f"...（其余 {remaining} 条评审意见已省略）")
            break
        selected.append(line)
        used += 1 + len(line)
    return "\n".join(selected) + "\n"


def _summarize_arch_and_data(arch: _ArchitectureDataDesign) -> str:
    """Build a compact deterministic summary of Stage 1 architecture and schema."""
    lines = [
        f"- 架构风格：{arch.architecture_style or '未指定'}",
        f"- 架构概述：{(arch.architecture_overview or '').strip()[:300]}",
        "- 服务列表：",
    ]
    if arch.services:
        for svc in arch.services:
            stack = ", ".join(str(x) for x in (svc.tech_stack or [])[:5])
            fids = ", ".join(str(x) for x in (svc.related_feature_ids or []))
            lines.append(
                f"  - {svc.name} [{stack}] (feature_ids: {fids or '无'}): "
                f"{(svc.responsibility or '').strip()[:120]}"
            )
    else:
        lines.append("  - 无")

    db = arch.db_schema
    lines.append(f"- 数据库（{db.database_type or 'PostgreSQL'}）：")
    if db.tables:
        for tbl in db.tables:
            fids = ", ".join(str(x) for x in (tbl.related_feature_ids or []))
            col_names = [
                str(c.get("name", "")).strip()
                for c in (tbl.columns or [])
                if isinstance(c, dict) and str(c.get("name", "")).strip()
            ]
            lines.append(
                f"  - {tbl.table_name} (feature_ids: {fids or '无'}): "
                f"列=[{', '.join(col_names)}]"
            )
    else:
        lines.append("  - 无服务端数据表")

    if db.relationships:
        lines.append("- 表间关系：")
        for rel in db.relationships[:15]:
            lines.append(f"  - {str(rel).strip()[:120]}")

    return "\n".join(lines)


def _merge_design_parts(
    arch: _ArchitectureDataDesign,
    api: _ApiDeliveryDesign,
) -> TechnicalDesign:
    """Combine Stage 1 and Stage 2 models into the canonical TechnicalDesign."""
    return TechnicalDesign(
        architecture_overview=arch.architecture_overview,
        architecture_style=arch.architecture_style,
        services=arch.services,
        db_schema=arch.db_schema,
        api_endpoints=api.api_endpoints,
        tech_risks=api.tech_risks,
        code_scaffold=api.code_scaffold,
    )


def _classify_validation_errors(
    errors: list[str],
    design: dict,
    required_ids: list[str],
) -> tuple[list[str], list[str]]:
    """Route deterministic validation errors to Stage 1 (arch/DB) and/or Stage 2 (API)."""
    arch_errors: list[str] = []
    api_errors: list[str] = []
    required_set = set(required_ids)

    api_only_markers = ("duplicate API method/path", "invalid API endpoint", "server API endpoints")
    arch_only_markers = (
        "duplicate database table",
        "missing id column",
        "missing created_at column",
        "server database tables",
        "has no service mapping",
        "features missing technical mapping",
    )

    for err in errors:
        if any(marker in err for marker in api_only_markers):
            api_errors.append(err)
        elif any(marker in err for marker in arch_only_markers):
            arch_errors.append(err)
        elif "unknown feature ids" in err:
            arch_items = list(design.get("services") or []) + list(
                (design.get("db_schema") or {}).get("tables") or []
            )
            arch_refs = {
                str(fid) for item in arch_items for fid in (item.get("related_feature_ids") or [])
            }
            api_refs = {
                str(fid)
                for item in (design.get("api_endpoints") or [])
                for fid in (item.get("related_feature_ids") or [])
            }
            in_arch = bool(arch_refs - required_set)
            in_api = bool(api_refs - required_set)
            if in_arch:
                arch_errors.append(err)
            if in_api:
                api_errors.append(err)
            if not in_arch and not in_api:
                arch_errors.append(err)
                api_errors.append(err)
        else:
            arch_errors.append(err)
            api_errors.append(err)

    return arch_errors, api_errors


def _format_existing_design_summary(design: dict | None, max_chars: int = 6000) -> str:
    """Format a compact summary of the previous technical design for incremental revision."""
    if not isinstance(design, dict) or not design:
        return ""
    db_schema = design.get("db_schema") or {}
    tables = [
        {
            "table_name": tbl.get("table_name"),
            "columns": [
                (
                    f"{c.get('name')}:{c.get('type')}"
                    + (" NOT NULL" if c.get("nullable") is False else "")
                    + (f" ({str(c.get('description'))[:40]})" if c.get("description") else "")
                )
                for c in (tbl.get("columns") or [])
                if isinstance(c, dict) and c.get("name")
            ],
            "related_feature_ids": tbl.get("related_feature_ids") or [],
        }
        for tbl in (db_schema.get("tables") or [])
        if isinstance(tbl, dict)
    ]
    endpoints = [
        f"{ep.get('method', '')} {ep.get('path', '')} ({', '.join(ep.get('related_feature_ids') or [])}) - {str(ep.get('description') or '')[:80]}"
        for ep in (design.get("api_endpoints") or [])
        if isinstance(ep, dict)
    ]
    payload = {
        "architecture_style": design.get("architecture_style", ""),
        "database_type": db_schema.get("database_type", ""),
        "services": [
            {"name": s.get("name"), "related_feature_ids": s.get("related_feature_ids") or []}
            for s in (design.get("services") or [])
            if isinstance(s, dict)
        ],
        "tables": tables,
        "api_endpoints": endpoints,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n...[truncated]"
    return (
        "以下是上一版技术设计摘要。请在此基础上做【定向修订】：保留未涉及问题的服务、表结构与 API 端点，"
        "逐条修复上述评审或人工反馈中指出的问题，避免推倒重来引入新矛盾：\n"
        + text
        + "\n"
    )


def engineer_node(state: AgentState) -> dict:
    """Engineer 节点：基于 PRD 分两阶段生成完整技术设计方案。"""
    logger.info("Engineer Agent 开始执行", extra={"node": "engineer"})

    prd_doc = state.get("prd_doc", {})
    clarified_req = state.get("clarified_requirement", {})
    review_result = state.get("review_result")
    metadata = state.get("metadata", {}) or {}
    human_feedback = str(state.get("human_feedback") or "").strip()
    is_revision = bool(
        state.get("human_approved") is False
        or state.get("steer_instructions")
        or (review_result and not review_result.get("passed", False))
    )

    context_sections: list[str] = []
    if is_revision and human_feedback:
        context_sections.append(
            f"人工驳回/补充修改要求（必须优先逐条落实，并在对应表与接口中体现）：\n{human_feedback}\n"
        )
    review_feedback = _format_review_feedback(review_result)
    if review_feedback:
        context_sections.append(review_feedback)
    if is_revision:
        existing_summary = _format_existing_design_summary(state.get("technical_design"))
        if existing_summary:
            context_sections.append(existing_summary)
    extra_context = "\n".join(context_sections)

    # Tool calling 预热阶段：让 LLM 主动决定是否检索 memory，而非每次强制注入
    # memory_enabled 时才启用，否则跳过，memory_context 保持空字符串
    memory_hits: list[dict] = []
    memory_context = ""
    if _memory_enabled(metadata):
        memory_context, memory_hits = _run_tool_calling_phase(
            prd_doc, clarified_req, extra_context
        )

    # Split TechnicalDesign into two compact JSON-mode stages so large designs
    # stay well below completion token limits while keeping the same external contract.
    arch_llm = get_structured_llm(_ArchitectureDataDesign, method="json_mode")
    api_llm = get_structured_llm(_ApiDeliveryDesign, method="json_mode")

    task_memory_text = format_for_prompt(
        state.get("task_memory"),
        max_chars=get_settings().short_term_memory_max_chars,
    )

    few_shot_text = build_few_shot_for_task(prd_doc, clarified_req)

    shared_system = SystemMessage(content=ENGINEER_SYSTEM_PROMPT)
    shared_user_context = ENGINEER_USER_PROMPT.format(
        prd_doc=json.dumps(prd_doc, ensure_ascii=False, indent=2),
        clarified_requirement=json.dumps(clarified_req, ensure_ascii=False, indent=2),
        extra_context=extra_context,
        few_shot_examples=few_shot_text,
        task_memory=task_memory_text,
        memory_context=memory_context,
    )
    stage1_base_messages = [
        shared_system,
        HumanMessage(content=f"{shared_user_context}\n\n{ENGINEER_STAGE1_INSTRUCTION}"),
    ]

    # ReAct 循环：最多 3 轮，每轮检查覆盖率，不达标则按缺口对对应阶段补充
    _COVERAGE_THRESHOLD = 0.8
    _MAX_REACT_ITERATIONS = 3
    result_dict: dict = {}
    react_iterations = 0
    arch_part: _ArchitectureDataDesign | None = None
    api_part: _ApiDeliveryDesign | None = None
    stage2_base_messages: list = []
    run_stage1 = True
    run_stage2 = True
    pending_arch_feedback = ""
    pending_api_feedback = ""

    def build_stage2_base(arch: _ArchitectureDataDesign) -> list:
        arch_summary = _summarize_arch_and_data(arch)
        return [
            shared_system,
            HumanMessage(
                content=(
                    f"{shared_user_context}\n\n"
                    f"{ENGINEER_STAGE2_INSTRUCTION.format(arch_summary=arch_summary)}"
                )
            ),
        ]

    for react_iterations in range(1, _MAX_REACT_ITERATIONS + 1):
        if run_stage1:
            if pending_arch_feedback and arch_part is not None:
                stage1_messages = [
                    *stage1_base_messages,
                    AIMessage(content=json.dumps(arch_part.model_dump(), ensure_ascii=False)),
                    HumanMessage(content=pending_arch_feedback),
                ]
            else:
                stage1_messages = list(stage1_base_messages)
            arch_part = invoke_structured_with_repair(
                arch_llm,
                stage1_messages,
                schema_name="EngineerArchitectureData",
                max_repair_attempts=get_settings().node_repair_attempts,
            )
            pending_arch_feedback = ""
            stage2_base_messages = build_stage2_base(arch_part)

        if run_stage2:
            if pending_api_feedback and api_part is not None:
                stage2_messages = [
                    *stage2_base_messages,
                    AIMessage(content=json.dumps(api_part.model_dump(), ensure_ascii=False)),
                    HumanMessage(content=pending_api_feedback),
                ]
            else:
                stage2_messages = list(stage2_base_messages)
            api_part = invoke_structured_with_repair(
                api_llm,
                stage2_messages,
                schema_name="EngineerApiDelivery",
                max_repair_attempts=get_settings().node_repair_attempts,
            )
            pending_api_feedback = ""

        assert arch_part is not None and api_part is not None
        result = _merge_design_parts(arch_part, api_part)
        result_dict = result.model_dump()

        api_coverage = score_api_feature_coverage(prd_doc, result_dict)
        db_coverage = score_db_feature_coverage(prd_doc, result_dict)

        logger.info(
            f"Engineer ReAct 第 {react_iterations} 轮",
            extra={
                "node": "engineer",
                "api_coverage": round(api_coverage, 3),
                "db_coverage": round(db_coverage, 3),
            },
        )

        if api_coverage >= _COVERAGE_THRESHOLD and db_coverage >= _COVERAGE_THRESHOLD:
            break  # 覆盖率达标，退出循环

        if react_iterations == _MAX_REACT_ITERATIONS:
            break  # 达到上限，不再追加反馈消息

        # 把覆盖率问题反馈给 LLM
        missing = missing_feature_mappings(prd_doc, result_dict)
        coverage_info = (
            f"当前 API 覆盖率 {api_coverage:.0%}，DB 覆盖率 {db_coverage:.0%}，未达到 {_COVERAGE_THRESHOLD:.0%} 要求。"
        )

        # A self-critique adds a second model call. Only use it when the
        # coverage analysis found an actionable API or database gap.
        if get_settings().self_refine_enabled and (missing["api"] or missing["db"]):
            critique = engineer_self_critique(
                design_json=json.dumps(result_dict, ensure_ascii=False),
                prd_json=json.dumps(prd_doc, ensure_ascii=False),
                missing_api=missing["api"],
                missing_db=missing["db"],
                few_shot_text=few_shot_text,
            )
            missing_lines = []
            if missing["api"]:
                missing_lines.append(f"缺少 API 的模块：{', '.join(missing['api'])}")
            if missing["db"]:
                missing_lines.append(f"缺少 DB 表的模块：{', '.join(missing['db'])}")
            feedback = build_refined_feedback(
                self_critique=critique,
                coverage_info=coverage_info,
                missing_modules="\n".join(missing_lines),
            )
        else:
            feedback_lines = [
                coverage_info,
                "请补充以下功能模块的 API 端点和数据库表设计：",
            ]
            if missing["api"]:
                feedback_lines.append(f"缺少 API 的模块：{', '.join(missing['api'])}")
            if missing["db"]:
                feedback_lines.append(f"缺少 DB 表的模块：{', '.join(missing['db'])}")
            feedback_lines.append("请在原有设计基础上补充，保持其他内容不变，重新输出完整的技术设计。")
            feedback = "\n".join(feedback_lines)

        run_stage1 = db_coverage < _COVERAGE_THRESHOLD
        run_stage2 = api_coverage < _COVERAGE_THRESHOLD
        if not run_stage1 and not run_stage2:
            run_stage1 = True
            run_stage2 = True
        if run_stage1:
            pending_arch_feedback = (
                f"{feedback}\n请仅输出第 1 阶段字段（architecture_overview、architecture_style、services、db_schema）。"
            )
        if run_stage2:
            pending_api_feedback = (
                f"{feedback}\n请仅输出第 2 阶段字段（api_endpoints、tech_risks、code_scaffold）。"
            )

    required_ids = [str(item.get("feature_id")) for item in prd_doc.get("feature_modules") or [] if item.get("feature_id")]
    validation_state: dict = {}

    def validate_candidate(candidate: TechnicalDesign):
        design = normalize_client_only_design(prd_doc, candidate.model_dump())
        report = validate_engineer(design, prd_doc, required_ids)
        validation_state["design"] = design
        validation_state["mapping_repairs"] = {"api": [], "db": []}
        return report

    def repair_candidate(errors: list[str]) -> TechnicalDesign:
        nonlocal arch_part, api_part, stage2_base_messages
        current_design = validation_state["design"]
        arch_errors, api_errors = _classify_validation_errors(
            errors, current_design, required_ids
        )
        if arch_errors:
            current_arch_dict = {
                "architecture_overview": current_design.get("architecture_overview", ""),
                "architecture_style": current_design.get("architecture_style", ""),
                "services": current_design.get("services") or [],
                "db_schema": current_design.get("db_schema") or {},
            }
            arch_repair_messages = [
                *stage1_base_messages,
                AIMessage(content=json.dumps(current_arch_dict, ensure_ascii=False)),
                HumanMessage(content=(
                    "Engineer 第 1 阶段设计（架构、服务与数据表）未通过确定性校验。请保留原设计中有效的部分，逐项修复以下错误，"
                    "并只重新输出第 1 阶段字段（architecture_overview、architecture_style、services、db_schema）。"
                    "所有服务与数据表应关联已有 related_feature_ids；若这是纯前端项目，不要为了通过检查而虚构服务端数据库。\n"
                    + "\n".join(f"- {error}" for error in arch_errors)
                )),
            ]
            arch_part = invoke_structured_with_repair(
                arch_llm,
                arch_repair_messages,
                schema_name="EngineerArchitectureData",
                max_repair_attempts=get_settings().node_repair_attempts,
            )
            stage2_base_messages = build_stage2_base(arch_part)

        if api_errors:
            current_api_dict = {
                "api_endpoints": current_design.get("api_endpoints") or [],
                "tech_risks": current_design.get("tech_risks") or [],
                "code_scaffold": current_design.get("code_scaffold") or {},
            }
            api_repair_messages = [
                *stage2_base_messages,
                AIMessage(content=json.dumps(current_api_dict, ensure_ascii=False)),
                HumanMessage(content=(
                    "Engineer 第 2 阶段设计（API、技术风险与代码骨架）未通过确定性校验。请保留原设计中有效的部分，逐项修复以下错误，"
                    "并只重新输出第 2 阶段字段（api_endpoints、tech_risks、code_scaffold）。"
                    "所有 API 应关联已有 related_feature_ids；若这是纯前端项目，不要为了通过检查而虚构服务端 API。\n"
                    + "\n".join(f"- {error}" for error in api_errors)
                )),
            ]
            api_part = invoke_structured_with_repair(
                api_llm,
                api_repair_messages,
                schema_name="EngineerApiDelivery",
                max_repair_attempts=get_settings().node_repair_attempts,
            )

        assert arch_part is not None and api_part is not None
        return _merge_design_parts(arch_part, api_part)

    result, report, validation_repair_attempts = repair_until_valid(
        result,
        validate_candidate,
        repair_candidate,
        max_attempts=get_settings().node_repair_attempts,
    )
    if not report.passed:
        raise RuntimeError(
            f"Engineer validation failed after {validation_repair_attempts} repair attempts; Reviewer was not run: "
            + "; ".join(report.errors)
        )

    result_dict = validation_state["design"]
    coverage_repair = validation_state["mapping_repairs"]
    raw_prd_tech_coverage = score_prd_tech_coverage(prd_doc, result_dict)
    raw_api_coverage = score_api_feature_coverage(prd_doc, result_dict)
    raw_db_coverage = score_db_feature_coverage(prd_doc, result_dict)
    warnings_list = []
    if report.warnings:
        warnings_list.append(
            f"{len(report.warnings)} 项优先级功能缺少 API/DB 映射，交由 Reviewer 按业务判断："
            + "; ".join(report.warnings[:5])
        )
    if validation_repair_attempts:
        warnings_list.append(f"Engineer 业务校验后修复 {validation_repair_attempts} 轮")
    code_scaffold = result_dict.get("code_scaffold") or result.code_scaffold.model_dump()
    api_count = len(result_dict.get("api_endpoints") or [])
    table_count = len((result_dict.get("db_schema") or {}).get("tables") or [])

    logger.info(
        "Engineer Agent 执行完成",
        extra={
            "node": "engineer",
            "api_count": api_count,
            "table_count": table_count,
            "react_iterations": react_iterations,
            "coverage_repair_api_count": len(coverage_repair["api"]),
            "coverage_repair_db_count": len(coverage_repair["db"]),
        },
    )

    warnings_list = warnings_list
    if missing := coverage_repair.get("api") or []:
        warnings_list.append(f"修复了 {len(missing)} 个 API 覆盖率缺口")
    if missing := coverage_repair.get("db") or []:
        warnings_list.append(f"修复了 {len(missing)} 个 DB 覆盖率缺口")
    if react_iterations > 1:
        warnings_list.append(f"经过 {react_iterations} 轮 ReAct 才达标")

    task_mem = add_entry(
        state, "engineer",
        summary=f"设计了 {api_count} 个 API 端点、{table_count} 张 DB 表",
        key_decisions=[
            f"架构风格={result_dict.get('architecture_style', '')}",
            f"服务数={len(result_dict.get('services') or [])}",
        ],
        metrics={
            "api_count": api_count,
            "table_count": table_count,
            "react_iterations": react_iterations,
            "api_coverage": round(raw_api_coverage, 3),
            "db_coverage": round(raw_db_coverage, 3),
        },
        warnings=warnings_list,
    )

    return {
        "technical_design": result_dict,
        **task_mem,
        "code_scaffold": code_scaffold,
        "repair_attempted": False,
        "current_node": "engineer",
        "execution_logs": [
            {
                "node": "engineer",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "api_count": api_count,
                "table_count": table_count,
                "memory_hit_count": len(memory_hits),
                "coverage_repair": coverage_repair,
                "validation_passed": report.passed,
                "validation_repair_attempts": validation_repair_attempts,
            }
        ],
        "memory_hits": memory_hits,
        "metadata": {
            **metadata,
            "memory_context_used": bool(memory_context),
            "memory_hit_count": len(memory_hits),
            "react_iterations": react_iterations,
            "raw_prd_tech_coverage_rate": raw_prd_tech_coverage,
            "raw_api_feature_coverage_rate": raw_api_coverage,
            "raw_db_feature_coverage_rate": raw_db_coverage,
            "coverage_repair_applied": bool(coverage_repair["api"] or coverage_repair["db"]),
            "coverage_repair": coverage_repair,
            "engineer_validation_passed": report.passed,
            "engineer_validation_repair_attempts": validation_repair_attempts,
            "self_refine_engineer": int(react_iterations > 1 and get_settings().self_refine_enabled),
            "self_refine_coverage_delta": max(
                (
                    raw_api_coverage - (float(metadata.get("raw_api_feature_coverage_rate") or 0)),
                    raw_db_coverage - (float(metadata.get("raw_db_feature_coverage_rate") or 0)),
                ),
                default=0.0,
            ),
            "retrieved_case_similarity": max(
                [float(item.get("score") or 0) for item in memory_hits],
                default=None,
            ),
        },
    }


def _memory_enabled(metadata: dict) -> bool:
    if "memory_enabled" in metadata:
        return bool(metadata.get("memory_enabled"))
    return bool(get_settings().memory_enabled)


def _run_tool_calling_phase(
    prd_doc: dict,
    clarified_req: dict,
    extra_context: str,
) -> tuple[str, list[dict]]:
    """Tool calling 预热阶段：让 LLM 主动决定调用哪些工具收集上下文。

    返回 (memory_context_str, memory_hits_list)。
    最多执行 5 轮工具调用，防止无限循环。
    """
    tool_map = {t.name: t for t in ENGINEER_PREP_TOOLS}
    llm_with_tools = get_llm_with_tools(ENGINEER_PREP_TOOLS)

    feature_names = ", ".join(
        str(m.get("name", "")) for m in (prd_doc.get("feature_modules") or [])
        if isinstance(m, dict)
    )
    prep_prompt = (
        "你是一名技术架构师，即将为以下需求生成技术设计方案。\n"
        f"产品目标：{prd_doc.get('product_goal') or clarified_req.get('goal') or ''}\n"
        f"核心功能模块：{feature_names}\n"
        "请先使用工具检索相关历史案例或架构模式，为后续设计提供参考。"
        "如果不需要额外信息，直接回复'无需检索'即可。"
    )
    messages = [HumanMessage(content=prep_prompt)]

    all_memory_hits: list[dict] = []
    context_parts: list[str] = []

    for _ in range(5):
        response = llm_with_tools.invoke(messages)
        messages.append(response)

        if not response.tool_calls:
            break

        for tc in response.tool_calls:
            tool_name = tc["name"]
            tool_args = tc["args"]
            tool_id = tc["id"]

            if tool_name not in tool_map:
                result_content = f"未知工具：{tool_name}"
            else:
                try:
                    result_content = tool_map[tool_name].invoke(tool_args)
                except Exception as exc:
                    result_content = f"工具调用失败：{exc}"

            messages.append(ToolMessage(content=result_content, tool_call_id=tool_id))

            # 收集 search_memory 的原始 hits，用于 metadata 统计
            if tool_name == "search_memory" and result_content != "未找到相关记忆。":
                context_parts.append(result_content)
                raw_hits = search_memory_sync(
                    tool_args.get("query", ""),
                    top_k=get_settings().memory_top_k,
                    memory_types=[tool_args.get("memory_type", "case")],
                )
                all_memory_hits.extend(raw_hits)

    memory_context = "\n\n".join(context_parts)
    settings = get_settings()
    if len(memory_context) > settings.memory_context_max_chars:
        memory_context = memory_context[: settings.memory_context_max_chars].rstrip() + "\n...[truncated]"

    return memory_context, all_memory_hits
