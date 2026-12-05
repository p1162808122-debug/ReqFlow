from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from app.agents import engineer_agent, solution_agent
from app.harness.validation import ValidationReport, repair_until_valid
from app.schemas.design import APIEndpoint, TechnicalDesign
from app.schemas.prd import FeatureModule, NonFunctionalRequirement, PRDDocument, UserStory


def test_repair_until_valid_retries_with_reported_errors_and_obeys_budget():
    seen_errors = []

    def validate(value):
        return ValidationReport(value == "ready", [] if value == "ready" else ["required item missing"])

    def repair(errors):
        seen_errors.append(errors)
        return "ready"

    value, report, attempts = repair_until_valid(
        "incomplete", validate, repair, max_attempts=1
    )

    assert value == "ready"
    assert report.passed is True
    assert attempts == 1
    assert seen_errors == [["required item missing"]]


class FakeStructuredChain:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.messages = []

    def invoke(self, messages):
        self.messages.append(list(messages))
        return self.outputs.pop(0)


def _settings(repairs=1):
    return SimpleNamespace(
        short_term_memory_max_chars=1000,
        node_repair_attempts=repairs,
        self_refine_enabled=False,
        memory_enabled=False,
    )


def _prd(*, has_metric):
    return PRDDocument(
        product_name="待办清单",
        positioning="一个纯前端的个人待办清单",
        user_stories=[UserStory(role="用户", action="新增待办", benefit="记录事项")],
        feature_modules=[FeatureModule(name="新增待办", description="创建一条待办", priority="P1")],
        user_flows=[],
        non_functional_requirements=[
            NonFunctionalRequirement(category=category, description=f"满足{category}要求")
            for category in ("性能", "安全", "可用性")
        ],
        success_metrics=["新增待办成功率达到 99%"] if has_metric else [],
        out_of_scope=[],
    )


def test_solution_retries_business_validation_before_returning_prd(monkeypatch):
    chain = FakeStructuredChain([_prd(has_metric=False), _prd(has_metric=True)])
    monkeypatch.setattr(solution_agent, "get_structured_llm", lambda *args, **kwargs: chain)
    monkeypatch.setattr(solution_agent, "get_settings", lambda: _settings())
    monkeypatch.setattr(solution_agent, "format_for_prompt", lambda *args, **kwargs: "")
    monkeypatch.setattr(solution_agent, "build_few_shot_for_task", lambda **kwargs: "")
    monkeypatch.setattr(solution_agent, "add_entry", lambda *args, **kwargs: {})

    result = solution_agent.solution_node({
        "clarified_requirement": {"core_features": ["新增待办"]},
        "task_memory": [],
    })

    assert len(chain.messages) == 2
    assert "success_metrics cannot be empty" in chain.messages[1][-1].content
    assert result["prd_doc"]["success_metrics"]
    assert result["prd_doc"]["feature_modules"][0]["feature_id"]


def test_solution_stops_with_validation_errors_after_repair_budget(monkeypatch):
    chain = FakeStructuredChain([_prd(has_metric=False), _prd(has_metric=False)])
    monkeypatch.setattr(solution_agent, "get_structured_llm", lambda *args, **kwargs: chain)
    monkeypatch.setattr(solution_agent, "get_settings", lambda: _settings())
    monkeypatch.setattr(solution_agent, "format_for_prompt", lambda *args, **kwargs: "")
    monkeypatch.setattr(solution_agent, "build_few_shot_for_task", lambda **kwargs: "")
    monkeypatch.setattr(solution_agent, "add_entry", lambda *args, **kwargs: {})

    with pytest.raises(RuntimeError, match="PRD validation failed after 1 repair attempts"):
        solution_agent.solution_node({
            "clarified_requirement": {"core_features": ["新增待办"]},
            "task_memory": [],
        })


def _arch_design():
    return engineer_agent._ArchitectureDataDesign(
        architecture_overview="待办应用后端服务设计",
        architecture_style="单体服务",
        services=[{
            "name": "TodoService",
            "responsibility": "创建待办",
            "tech_stack": ["FastAPI"],
            "related_feature_ids": ["feature.todo.create"],
        }],
        db_schema={"tables": [{
            "table_name": "todos",
            "description": "待办事项表说明",
            "columns": [
                {"name": "id", "type": "uuid", "description": "SECRET_COLUMN_PROSE_PK"},
                {"name": "created_at", "type": "timestamp", "description": "SECRET_COLUMN_PROSE_TS"},
            ],
            "related_feature_ids": ["feature.todo.create"],
        }]},
    )


def _api_design(duplicate_endpoint: bool):
    endpoint = APIEndpoint(
        method="POST",
        path="/todos",
        description="创建待办",
        related_feature_ids=["feature.todo.create"],
    )
    endpoints = [endpoint, endpoint.model_copy(deep=True)] if duplicate_endpoint else [endpoint]
    return engineer_agent._ApiDeliveryDesign(
        api_endpoints=endpoints,
        tech_risks=[{"risk": "并发冲突", "impact": "low", "mitigation": "乐观锁"}],
        code_scaffold={"directory_structure": ["app/"], "key_files": [{"path": "app/main.py"}], "dependencies": ["fastapi"]},
    )


def test_engineer_repairs_validation_errors_before_returning_design(monkeypatch):
    chain = FakeStructuredChain([_arch_design(), _api_design(True), _api_design(False)])
    outputs = iter(chain.outputs)
    calls = []
    monkeypatch.setattr(engineer_agent, "get_structured_llm", lambda *args, **kwargs: chain)
    monkeypatch.setattr(engineer_agent, "invoke_structured_with_repair", lambda *args, **kwargs: calls.append(kwargs.get("schema_name")) or next(outputs))
    monkeypatch.setattr(engineer_agent, "get_settings", lambda: _settings())
    monkeypatch.setattr(engineer_agent, "format_for_prompt", lambda *args, **kwargs: "")
    monkeypatch.setattr(engineer_agent, "build_few_shot_for_task", lambda *args, **kwargs: "")
    monkeypatch.setattr(engineer_agent, "add_entry", lambda *args, **kwargs: {})
    monkeypatch.setattr(engineer_agent, "score_api_feature_coverage", lambda *args, **kwargs: 1.0)
    monkeypatch.setattr(engineer_agent, "score_db_feature_coverage", lambda *args, **kwargs: 1.0)
    monkeypatch.setattr(engineer_agent, "score_prd_tech_coverage", lambda *args, **kwargs: 1.0)

    result = engineer_agent.engineer_node({
        "prd_doc": {
            "positioning": "待办后端服务",
            "feature_modules": [{"name": "创建待办", "feature_id": "feature.todo.create"}],
        },
        "clarified_requirement": {"core_features": ["创建待办"]},
        "metadata": {"memory_enabled": False},
    })

    assert calls == ["EngineerArchitectureData", "EngineerApiDelivery", "EngineerApiDelivery"]
    assert result["metadata"]["engineer_validation_passed"] is True
    assert result["metadata"]["engineer_validation_repair_attempts"] == 1
    assert len(result["technical_design"]["api_endpoints"]) == 1


def test_engineer_repair_context_includes_previous_design(monkeypatch):
    chain = FakeStructuredChain([_arch_design(), _api_design(True), _api_design(False)])
    outputs = iter(chain.outputs)
    recorded_messages = []
    recorded_schemas = []

    def fake_invoke(*args, **kwargs):
        recorded_messages.append(list(args[1]))
        recorded_schemas.append(kwargs.get("schema_name"))
        return next(outputs)

    monkeypatch.setattr(engineer_agent, "get_structured_llm", lambda *args, **kwargs: chain)
    monkeypatch.setattr(engineer_agent, "invoke_structured_with_repair", fake_invoke)
    monkeypatch.setattr(engineer_agent, "get_settings", lambda: _settings())
    monkeypatch.setattr(engineer_agent, "format_for_prompt", lambda *args, **kwargs: "")
    monkeypatch.setattr(engineer_agent, "build_few_shot_for_task", lambda *args, **kwargs: "")
    monkeypatch.setattr(engineer_agent, "add_entry", lambda *args, **kwargs: {})
    monkeypatch.setattr(engineer_agent, "score_api_feature_coverage", lambda *args, **kwargs: 1.0)
    monkeypatch.setattr(engineer_agent, "score_db_feature_coverage", lambda *args, **kwargs: 1.0)
    monkeypatch.setattr(engineer_agent, "score_prd_tech_coverage", lambda *args, **kwargs: 1.0)

    engineer_agent.engineer_node({
        "prd_doc": {
            "positioning": "待办后端服务",
            "feature_modules": [{"name": "创建待办", "feature_id": "feature.todo.create"}],
        },
        "clarified_requirement": {"core_features": ["创建待办"]},
        "metadata": {"memory_enabled": False},
    })

    assert len(recorded_messages) == 3
    assert recorded_schemas == ["EngineerArchitectureData", "EngineerApiDelivery", "EngineerApiDelivery"]
    assert "TodoService" in recorded_messages[1][-1].content
    assert "todos" in recorded_messages[1][-1].content
    assert "created_at" in recorded_messages[1][-1].content
    assert isinstance(recorded_messages[2][-2], AIMessage)
    assert "/todos" in recorded_messages[2][-2].content
    assert "duplicate API method/path" in recorded_messages[2][-1].content


def test_engineer_two_stage_merges_design_and_passes_compact_summary(monkeypatch):
    chain = FakeStructuredChain([_arch_design(), _api_design(False)])
    outputs = iter(chain.outputs)
    recorded_messages = []

    def fake_invoke(*args, **kwargs):
        recorded_messages.append(list(args[1]))
        return next(outputs)

    monkeypatch.setattr(engineer_agent, "get_structured_llm", lambda *args, **kwargs: chain)
    monkeypatch.setattr(engineer_agent, "invoke_structured_with_repair", fake_invoke)
    monkeypatch.setattr(engineer_agent, "get_settings", lambda: _settings())
    monkeypatch.setattr(engineer_agent, "format_for_prompt", lambda *args, **kwargs: "")
    monkeypatch.setattr(engineer_agent, "build_few_shot_for_task", lambda *args, **kwargs: "")
    monkeypatch.setattr(engineer_agent, "add_entry", lambda *args, **kwargs: {})
    monkeypatch.setattr(engineer_agent, "score_api_feature_coverage", lambda *args, **kwargs: 1.0)
    monkeypatch.setattr(engineer_agent, "score_db_feature_coverage", lambda *args, **kwargs: 1.0)
    monkeypatch.setattr(engineer_agent, "score_prd_tech_coverage", lambda *args, **kwargs: 1.0)

    result = engineer_agent.engineer_node({
        "prd_doc": {
            "positioning": "待办后端服务",
            "feature_modules": [{"name": "创建待办", "feature_id": "feature.todo.create"}],
        },
        "clarified_requirement": {"core_features": ["创建待办"]},
        "metadata": {"memory_enabled": False},
    })

    assert len(recorded_messages) == 2
    assert recorded_messages[0][0].content == recorded_messages[1][0].content
    stage1_prefix = recorded_messages[0][-1].content.split("当前为技术设计第 1 阶段")[0]
    stage2_prefix = recorded_messages[1][-1].content.split("以下是第 1 阶段已确定的架构")[0]
    assert stage1_prefix == stage2_prefix

    stage2_prompt = recorded_messages[1][-1].content
    assert "todos" in stage2_prompt
    assert "id, created_at" in stage2_prompt
    assert "SECRET_COLUMN_PROSE_PK" not in stage2_prompt
    assert "SECRET_COLUMN_PROSE_TS" not in stage2_prompt

    td = result["technical_design"]
    assert td["architecture_overview"] == "待办应用后端服务设计"
    assert td["services"][0]["name"] == "TodoService"
    assert td["db_schema"]["tables"][0]["table_name"] == "todos"
    assert td["api_endpoints"][0]["path"] == "/todos"
    assert td["tech_risks"][0]["risk"] == "并发冲突"
    assert result["code_scaffold"]["dependencies"] == ["fastapi"]


def test_engineer_review_feedback_prioritizes_critical_and_bounds_length():
    issues = [
        {
            "severity": "low",
            "target": "engineer",
            "description": f"LOW_ISSUE_{i} " + ("低优先级详情 " * 30),
            "suggestion": "低优先级修改建议",
        }
        for i in range(8)
    ] + [
        {
            "severity": "high",
            "target": "engineer",
            "description": f"HIGH_ISSUE_{i} " + ("高优先级详情 " * 25),
            "suggestion": "高优先级修改建议",
        }
        for i in range(4)
    ] + [
        {
            "severity": "critical",
            "target": "engineer",
            "description": f"CRITICAL_ISSUE_{i} " + ("严重缺表问题 " * 20),
            "suggestion": "严重问题修改建议",
        }
        for i in range(3)
    ]
    formatted = engineer_agent._format_review_feedback({
        "passed": False,
        "suggestions": ["补充核心持久化表"],
        "issues": issues,
    })

    assert len(formatted) <= 3200
    assert "CRITICAL_ISSUE_0" in formatted
    assert "已省略" in formatted
    assert "LOW_ISSUE_0" not in formatted or formatted.index("CRITICAL_ISSUE_0") < formatted.index("LOW_ISSUE_0")


def test_engineer_does_not_return_invalid_design_to_reviewer(monkeypatch):
    chain = FakeStructuredChain([_arch_design(), _api_design(True), _api_design(True)])
    outputs = iter(chain.outputs)
    monkeypatch.setattr(engineer_agent, "get_structured_llm", lambda *args, **kwargs: chain)
    monkeypatch.setattr(engineer_agent, "invoke_structured_with_repair", lambda *args, **kwargs: next(outputs))
    monkeypatch.setattr(engineer_agent, "get_settings", lambda: _settings())
    monkeypatch.setattr(engineer_agent, "format_for_prompt", lambda *args, **kwargs: "")
    monkeypatch.setattr(engineer_agent, "build_few_shot_for_task", lambda *args, **kwargs: "")
    monkeypatch.setattr(engineer_agent, "add_entry", lambda *args, **kwargs: {})
    monkeypatch.setattr(engineer_agent, "score_api_feature_coverage", lambda *args, **kwargs: 1.0)
    monkeypatch.setattr(engineer_agent, "score_db_feature_coverage", lambda *args, **kwargs: 1.0)
    monkeypatch.setattr(engineer_agent, "score_prd_tech_coverage", lambda *args, **kwargs: 1.0)

    with pytest.raises(RuntimeError, match="Reviewer was not run: duplicate API method/path"):
        engineer_agent.engineer_node({
            "prd_doc": {
                "positioning": "待办后端服务",
                "feature_modules": [{"name": "创建待办", "feature_id": "feature.todo.create"}],
            },
            "clarified_requirement": {"core_features": ["创建待办"]},
            "metadata": {"memory_enabled": False},
        })
