"""Tests for structured clarification options in Planner and Clarification schemas."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.agents.orchestrator_agent import human_clarification_node
from app.agents.planner_agent import planner_node
from app.schemas.requirement import ClarificationQuestion, ClarifiedRequirement


def test_needs_clarification_triggers_for_any_open_question_or_empty_features():
    clear_req = ClarifiedRequirement(
        goal="构建轻量任务管理工具",
        core_features=["任务看板"],
        open_questions=[],
    )
    assert clear_req.needs_clarification is False

    one_question_req = ClarifiedRequirement(
        goal="构建轻量任务管理工具",
        core_features=["任务看板"],
        open_questions=[
            ClarificationQuestion(
                question="首期部署形态是？",
                options=["单团队私有化部署", "多租户 SaaS"],
                allow_multiple=False,
                recommended_option="单团队私有化部署",
            )
        ],
    )
    assert one_question_req.needs_clarification is True

    empty_features_req = ClarifiedRequirement(
        goal="构建工具",
        core_features=[],
        open_questions=[],
    )
    assert empty_features_req.needs_clarification is True


def test_planner_node_preserves_all_structured_questions_without_truncation():
    questions = [
        ClarificationQuestion(
            question=f"关键问题 {i}",
            options=[f"选项A-{i}", f"选项B-{i}"],
            allow_multiple=(i % 2 == 0),
            recommended_option=f"选项A-{i}",
        )
        for i in range(1, 7)
    ]
    fake_result = ClarifiedRequirement(
        goal="构建企业客服 Agent",
        core_features=["知识库检索", "工单流转", "多轮对话"],
        open_questions=questions,
        assumptions=["首期仅支持中文"],
    )
    fake_llm = MagicMock()
    fake_llm.invoke.return_value = fake_result

    with patch("app.agents.planner_agent.get_structured_llm", return_value=fake_llm):
        output = planner_node({"user_input": "帮我做一个客服 Agent", "task_memory": []})

    assert output["needs_human_clarification"] is True
    saved_questions = output["clarified_requirement"]["open_questions"]
    assert len(saved_questions) == 6
    assert saved_questions[0] == {
        "question": "关键问题 1",
        "options": ["选项A-1", "选项B-1"],
        "allow_multiple": False,
        "recommended_option": "选项A-1",
    }
    assert saved_questions[1]["allow_multiple"] is True

    warnings = output["task_memory"][-1]["warnings"]
    assert warnings == ["待澄清问题：关键问题 1, 关键问题 2, 关键问题 3, 关键问题 4"]


def test_planner_node_skips_clarification_after_human_confirmation():
    fake_result = ClarifiedRequirement(
        goal="构建企业客服 Agent",
        core_features=["知识库检索"],
        open_questions=[
            ClarificationQuestion(
                question="是否接入外部工单？",
                options=["仅自有后台闭环", "接入飞书"],
                allow_multiple=False,
                recommended_option="仅自有后台闭环",
            )
        ],
    )
    fake_llm = MagicMock()
    fake_llm.invoke.return_value = fake_result

    with patch("app.agents.planner_agent.get_structured_llm", return_value=fake_llm):
        output = planner_node({
            "user_input": "帮我做一个客服 Agent",
            "human_feedback": "1. 是否接入外部工单？\n   答：仅自有后台闭环",
            "human_clarification_confirmed": True,
            "task_memory": [],
        })

    assert output["needs_human_clarification"] is False


def test_human_clarification_node_passes_structured_questions_to_interrupt():
    structured_questions = [
        {
            "question": "需要支持哪些文档格式？",
            "options": ["PDF", "Markdown", "Word"],
            "allow_multiple": True,
            "recommended_option": "PDF",
        }
    ]
    formatted_answer = "1. 需要支持哪些文档格式？\n   答：PDF、其他：Notion 导出"

    with patch("app.agents.orchestrator_agent.interrupt", return_value=formatted_answer) as mock_interrupt:
        output = human_clarification_node({
            "clarified_requirement": {"open_questions": structured_questions}
        })

    mock_interrupt.assert_called_once_with({
        "type": "clarification",
        "message": "需求存在待澄清的问题，请补充信息：",
        "open_questions": structured_questions,
    })
    assert output["human_feedback"] == formatted_answer
    assert output["needs_human_clarification"] is False
    assert output["human_clarification_confirmed"] is True
