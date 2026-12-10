from types import SimpleNamespace

from app.agents import engineer_agent, repairer_agent, reviewer_agent
from app.core.config import get_settings
from app.graph.router import route_after_human_approval, route_after_reviewer
from app.harness.coverage import (
    missing_feature_mappings,
    repair_feature_mappings,
    score_api_feature_coverage,
    score_db_feature_coverage,
)
from app.schemas.design import APIEndpoint, DBTable
from app.schemas.review import ReviewTargetType


class _FakeChain:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(list(messages))
        return self.outputs.pop(0)


def _base_prd():
    return {
        "positioning": "基于 FastAPI 和 MySQL 的在线教育平台，需要后端服务与数据库。",
        "feature_modules": [
            {
                "name": "课程浏览与免费报名",
                "description": "学员浏览课程并免费报名",
                "priority": "P0",
                "feature_id": "feature.course.enroll",
                "sub_features": ["课程列表 token 检索", "免费报名"],
            },
            {
                "name": "学习进度与断点续播",
                "description": "记录观看秒数和完成度",
                "priority": "P1",
                "feature_id": "feature.learning.progress",
                "sub_features": ["进度上报"],
            },
        ],
    }


def _base_design():
    return {
        "architecture_overview": "FastAPI 单体 + MySQL",
        "architecture_style": "单体",
        "services": [
            {
                "name": "CourseService",
                "responsibility": "课程与学习管理",
                "tech_stack": ["FastAPI"],
                "related_feature_ids": ["feature.course.enroll", "feature.learning.progress"],
            }
        ],
        "db_schema": {
            "database_type": "MySQL 8.0",
            "tables": [
                {
                    "table_name": "enrollments",
                    "description": "报名表",
                    "columns": [
                        {"name": "id", "type": "bigint", "nullable": False, "description": "PK"},
                        {"name": "status", "type": "ENUM('ACTIVE','DROPPED')", "nullable": False, "description": "报名状态"},
                        {"name": "created_at", "type": "datetime", "nullable": False, "description": "创建时间"},
                    ],
                    "related_feature_ids": ["feature.course.enroll"],
                },
                {
                    "table_name": "progress_records",
                    "description": "学习记录",
                    "columns": [
                        {"name": "id", "type": "bigint", "nullable": False, "description": "PK"},
                        {"name": "watched_seconds", "type": "int", "nullable": False, "description": "观看秒数"},
                        {"name": "created_at", "type": "datetime", "nullable": False, "description": "创建时间"},
                    ],
                    "related_feature_ids": ["feature.learning.progress"],
                },
            ],
            "relationships": [],
        },
        "api_endpoints": [
            {
                "method": "POST",
                "path": "/api/courses/{courseId}/enrollments",
                "description": "报名或取消",
                "request_body": "status: ACTIVE|CANCELLED",
                "response_body": "enrollment",
                "auth_required": True,
                "related_feature_ids": ["feature.course.enroll"],
            },
            {
                "method": "PUT",
                "path": "/api/chapters/{chapterId}/progress",
                "description": "更新学习进度",
                "request_body": "watched_seconds",
                "response_body": "ok",
                "auth_required": True,
                "related_feature_ids": ["feature.learning.progress"],
            },
        ],
        "tech_risks": [],
        "code_scaffold": {"directory_structure": [], "key_files": [], "dependencies": []},
    }


def test_coverage_uses_exact_feature_ids_and_never_injects_placeholders():
    prd = _base_prd()
    design = _base_design()

    assert score_api_feature_coverage(prd, design) == 1.0
    assert score_db_feature_coverage(prd, design) == 1.0
    assert missing_feature_mappings(prd, design) == {"api": [], "db": []}

    # Remove progress API; even if another endpoint mentions "token", exact feature_id catches the gap.
    design_missing_api = _base_design()
    design_missing_api["api_endpoints"] = [
        {
            "method": "POST",
            "path": "/api/courses/{courseId}/enrollments",
            "description": "token protected enrollment",
            "related_feature_ids": ["feature.course.enroll"],
        }
    ]
    assert missing_feature_mappings(prd, design_missing_api) == {
        "api": ["学习进度与断点续播"],
        "db": [],
    }

    repaired, added = repair_feature_mappings(prd, design_missing_api)
    assert added == {"api": [], "db": []}
    assert len(repaired["api_endpoints"]) == 1
    assert all("/feature-modules/" not in ep["path"] for ep in repaired["api_endpoints"])


def test_reviewer_reconciles_passed_when_score_meets_threshold_without_critical():
    prd = _base_prd()
    design = _base_design()

    # Case 1: LLM scored 7.2 with 0 critical issues but erroneously returned passed=False.
    review = reviewer_agent._apply_rule_based_adjustment(
        {
            "overall_score": 7.2,
            "prd_score": 8.0,
            "tech_score": 7.1,
            "passed": False,
            "reflow_target": ReviewTargetType.ENGINEER,
            "issues": [
                {"category": "完整性", "severity": "high", "description": "Minor detail", "suggestion": "Fix", "target": ReviewTargetType.ENGINEER},
            ],
            "suggestions": [],
            "summary": "Looks good overall.",
        },
        prd,
        design,
    )
    assert review["passed"] is True
    assert review["reflow_target"] == ReviewTargetType.NONE

    # Case 2: Only medium/low suggestions -> lifted cleanly to pass range.
    review_minor = reviewer_agent._apply_rule_based_adjustment(
        {
            "overall_score": 6.8,
            "prd_score": 8.0,
            "tech_score": 6.8,
            "passed": False,
            "reflow_target": ReviewTargetType.ENGINEER,
            "issues": [
                {"category": "完整性", "severity": "medium", "description": "Nice to have export", "suggestion": "Optional", "target": ReviewTargetType.ENGINEER},
            ],
            "suggestions": [],
            "summary": "Only minor suggestions.",
        },
        prd,
        design,
    )
    assert review_minor["overall_score"] >= 7.2
    assert review_minor["passed"] is True

    # Case 3: Genuine critical issue keeps passed=False.
    review_crit = reviewer_agent._apply_rule_based_adjustment(
        {
            "overall_score": 7.2,
            "prd_score": 8.0,
            "tech_score": 7.0,
            "passed": False,
            "reflow_target": ReviewTargetType.ENGINEER,
            "issues": [
                {"category": "完整性", "severity": "critical", "description": "Core feature missing", "suggestion": "Add", "target": ReviewTargetType.ENGINEER},
            ],
            "suggestions": [],
            "summary": "Critical blocker.",
        },
        prd,
        design,
    )
    assert review_crit["passed"] is False


def test_repairer_applies_surgical_patch_from_reviewer_issues(monkeypatch):
    prd = _base_prd()
    design = _base_design()
    design["db_schema"]["tables"].append({
        "table_name": "feature_feature_11_records",
        "description": "placeholder",
        "columns": [
            {"name": "id", "type": "uuid", "nullable": False, "description": "id"},
            {"name": "created_at", "type": "timestamp", "nullable": False, "description": "ts"},
        ],
        "related_feature_ids": ["feature.course.enroll"],
    })

    patch_output = repairer_agent.RepairOutput(
        upsert_tables=[
            DBTable(
                table_name="enrollments",
                description="报名表",
                columns=[
                    {"name": "id", "type": "bigint", "nullable": False, "description": "PK"},
                    {"name": "status", "type": "ENUM('ACTIVE','CANCELLED')", "nullable": False, "description": "统一状态"},
                    {"name": "created_at", "type": "datetime", "nullable": False, "description": "创建时间"},
                ],
                related_feature_ids=["feature.course.enroll"],
            )
        ],
        upsert_endpoints=[
            APIEndpoint(
                method="POST",
                path="/api/courses/{courseId}/enrollments",
                description="报名或取消",
                request_body="status: ACTIVE|CANCELLED",
                response_body="enrollment",
                auth_required=True,
                related_feature_ids=["feature.course.enroll"],
            )
        ],
        remove_table_names=["feature_feature_11_records"],
    )

    chain = _FakeChain([patch_output])
    monkeypatch.setattr(repairer_agent, "get_structured_llm", lambda *args, **kwargs: chain)
    monkeypatch.setattr(repairer_agent, "get_settings", lambda: SimpleNamespace(node_repair_attempts=1))
    monkeypatch.setattr(repairer_agent, "add_entry", lambda *args, **kwargs: {})

    result = repairer_agent.repairer_node({
        "prd_doc": prd,
        "technical_design": design,
        "review_result": {
            "passed": False,
            "reflow_target": "engineer",
            "issues": [
                {
                    "severity": "high",
                    "description": "enrollments.status 枚举不一致且存在占位表 feature_feature_11_records",
                    "suggestion": "统一为 CANCELLED 并删除占位表",
                    "target": "engineer",
                }
            ],
        },
        "task_memory": [],
    })

    assert len(chain.calls) == 1
    assert "enrollments.status 枚举不一致" in chain.calls[0][-1].content
    updated = result["technical_design"]
    table_names = [t["table_name"] for t in updated["db_schema"]["tables"]]
    assert "feature_feature_11_records" not in table_names
    assert table_names == ["enrollments", "progress_records"]
    enroll_tbl = next(t for t in updated["db_schema"]["tables"] if t["table_name"] == "enrollments")
    assert any("CANCELLED" in c["type"] for c in enroll_tbl["columns"])
    assert result["repair_attempted"] is True


def test_engineer_receives_human_rejection_feedback_and_existing_design(monkeypatch):
    prd = _base_prd()
    design = _base_design()
    arch_out = engineer_agent._ArchitectureDataDesign(
        architecture_overview=design["architecture_overview"],
        architecture_style=design["architecture_style"],
        services=design["services"],
        db_schema=design["db_schema"],
    )
    api_out = engineer_agent._ApiDeliveryDesign(
        api_endpoints=design["api_endpoints"],
        tech_risks=[],
        code_scaffold=design["code_scaffold"],
    )

    recorded_messages = []

    def fake_invoke(_llm, messages, **_kwargs):
        recorded_messages.append(list(messages))
        return arch_out if len(recorded_messages) == 1 else api_out

    monkeypatch.setattr(engineer_agent, "get_structured_llm", lambda *args, **kwargs: None)
    monkeypatch.setattr(engineer_agent, "invoke_structured_with_repair", fake_invoke)
    monkeypatch.setattr(
        engineer_agent,
        "get_settings",
        lambda: SimpleNamespace(short_term_memory_max_chars=1000, node_repair_attempts=1, self_refine_enabled=False, memory_enabled=False),
    )
    monkeypatch.setattr(engineer_agent, "format_for_prompt", lambda *args, **kwargs: "")
    monkeypatch.setattr(engineer_agent, "build_few_shot_for_task", lambda *args, **kwargs: "")
    monkeypatch.setattr(engineer_agent, "add_entry", lambda *args, **kwargs: {})

    result = engineer_agent.engineer_node({
        "prd_doc": prd,
        "clarified_requirement": {"core_features": []},
        "technical_design": design,
        "human_approved": False,
        "human_feedback": "请把 enrollments.status 改为 CANCELLED",
        "review_result": {
            "passed": False,
            "reflow_target": "engineer",
            "issues": [{"severity": "high", "target": "engineer", "description": "枚举不一致", "suggestion": "统一状态"}],
        },
        "metadata": {"memory_enabled": False},
    })

    stage1_prompt = recorded_messages[0][-1].content
    stage2_prompt = recorded_messages[1][-1].content
    assert "请把 enrollments.status 改为 CANCELLED" in stage1_prompt
    assert "请把 enrollments.status 改为 CANCELLED" in stage2_prompt
    assert "枚举不一致" in stage1_prompt
    assert "progress_records" in stage1_prompt
    assert result["repair_attempted"] is False


def test_human_rejection_routes_to_engineer_unless_solution_is_targeted():
    prd = _base_prd()
    design = _base_design()

    assert route_after_human_approval({
        "human_approved": False,
        "prd_doc": prd,
        "technical_design": design,
        "review_result": {"passed": False, "reflow_target": "engineer"},
    }) == "engineer"

    assert route_after_human_approval({
        "human_approved": False,
        "prd_doc": prd,
        "technical_design": design,
        "review_result": {"passed": False, "reflow_target": "solution"},
    }) == "solution"

    assert route_after_human_approval({"human_approved": True}) == "package_output"

    # Default reflow limit is 3, letting repairer (1) and engineer (2) both run before stopping at human_approval (3).
    assert get_settings().max_reflow_count >= 3
    assert route_after_reviewer({
        "review_result": {"passed": False, "reflow_target": "engineer"},
        "reflow_count": 2,
        "repair_attempted": True,
    }) == "engineer"
    assert route_after_reviewer({
        "review_result": {"passed": False, "reflow_target": "engineer"},
        "reflow_count": 3,
        "repair_attempted": True,
    }) == "human_approval"


def test_first_round_objective_gap_blocks_auto_pass():
    prd = _base_prd()
    design = _base_design()
    # 学习进度与断点续播 has no API mapping -> objective gap (missing_api non-empty)
    design["api_endpoints"] = design["api_endpoints"][:1]
    assert missing_feature_mappings(prd, design)["api"] == ["学习进度与断点续播"]

    review = {
        "overall_score": 7.2,
        "prd_score": 8.0,
        "tech_score": 7.1,
        "passed": True,
        "reflow_target": ReviewTargetType.NONE,
        "issues": [
            {"category": "完整性", "severity": "medium", "description": "minor", "suggestion": "", "target": ReviewTargetType.ENGINEER},
        ],
        "suggestions": [],
        "summary": "",
    }

    # First review round: score >= 7 with no critical, yet the gap blocks auto-pass.
    first = reviewer_agent._apply_rule_based_adjustment(dict(review), prd, design, first_round=True)
    assert first["passed"] is False
    assert first["reflow_target"] == ReviewTargetType.ENGINEER
    # fe7abd8d-style borderline: score exactly 7.0 is also blocked on objective gaps.
    borderline = reviewer_agent._apply_rule_based_adjustment(
        {**review, "overall_score": 7.0}, prd, design, first_round=True,
    )
    assert borderline["passed"] is False
    # The failure routes to repairer (reflow=0, not attempted).
    assert route_after_reviewer({
        "review_result": {"passed": False, "reflow_target": "engineer"},
        "reflow_count": 0,
        "repair_attempted": False,
    }) == "repairer"

    # Later rounds keep the existing loose standard: auto-pass at >= 7 without critical.
    later = reviewer_agent._apply_rule_based_adjustment(dict(review), prd, design, first_round=False)
    assert later["passed"] is True
    # Even in the first round, a fully mapped design still auto-passes normally.
    clean = reviewer_agent._apply_rule_based_adjustment(dict(review), prd, _base_design(), first_round=True)
    assert clean["passed"] is True


def test_budget_drift_beyond_prompt_caps_warns_not_fails():
    from app.harness.validation import validate_engineer

    prd = _base_prd()
    design = _base_design()
    required_ids = [m["feature_id"] for m in prd["feature_modules"]]
    both = list(required_ids)
    design["api_endpoints"] = [
        {"method": "GET", "path": f"/api/extra/{i}", "related_feature_ids": both}
        for i in range(25)
    ]
    design["db_schema"]["tables"] = [
        {
            "table_name": f"extra_table_{i}",
            "columns": [{"name": "id"}, {"name": "created_at"}],
            "related_feature_ids": both,
        }
        for i in range(14)
    ]

    report = validate_engineer(design, prd, required_ids)
    assert report.passed  # warnings only; budget is not a hard error
    assert any("exceeds design budget of 24" in w for w in report.warnings)
    assert any("exceeds design budget of 12" in w for w in report.warnings)
