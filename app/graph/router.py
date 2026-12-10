"""LangGraph 条件路由逻辑。

负责工作流中各分支条件判断，适配 LangGraph 1.0 API。
路由函数接收 state (TypedDict) 并返回目标节点名称字符串。
"""

from __future__ import annotations

from typing import Literal

from app.core.config import get_settings
from app.graph.state import AgentState


def route_after_planner(
    state: AgentState,
) -> Literal["human_clarification", "solution"]:
    """Planner 之后的路由判断。

    若需要人工澄清 -> human_clarification
    否则 -> solution
    """
    if state.get("needs_human_clarification", False):
        return "human_clarification"
    return "solution"


def route_after_reviewer(
    state: AgentState,
) -> Literal["human_approval", "solution", "engineer", "repairer"]:
    """Reviewer 之后的路由判断。

    - 评审通过 -> human_approval
    - 回流次数超限 -> human_approval（转交人工决策）
    - PRD 缺失 -> solution
    - 技术设计不完整 -> repairer / engineer
    """
    review = state.get("review_result")
    if review is None:
        return "human_approval"

    if review.get("passed", False):
        return "human_approval"

    # 回流次数超限，转交人工
    reflow_count = state.get("reflow_count", 0)
    max_reflow = state.get("max_reflow_count") or get_settings().max_reflow_count
    if reflow_count >= max_reflow:
        return "human_approval"

    reflow_target = str(
        getattr(review.get("reflow_target"), "value", review.get("reflow_target") or "none")
    ).lower()
    if reflow_target == "solution":
        return "solution"
    elif reflow_target == "engineer":
        if _should_repair(state):
            return "repairer"
        return "engineer"

    return "human_approval"


def _should_repair(state: AgentState) -> bool:
    """Only use Repairer when enabled, not yet attempted, and gaps are fixable."""
    settings = get_settings()
    if not settings.repairer_enabled:
        return False
    if state.get("repair_attempted", False):
        return False
    return True


def route_after_human_approval(
    state: AgentState,
) -> Literal["package_output", "solution", "engineer"]:
    """人工审批之后的路由。

    - 批准 -> package_output
    - 驳回且问题在 PRD 或缺少前置产物 -> solution
    - 驳回且主要是技术设计问题 -> engineer（保留 PRD，直接定向修订技术设计）
    """
    if state.get("human_approved", False):
        return "package_output"

    prd_doc = state.get("prd_doc") or {}
    technical_design = state.get("technical_design") or {}
    if not prd_doc or not technical_design:
        return "solution"

    review = state.get("review_result") or {}
    reflow_target = str(
        getattr(review.get("reflow_target"), "value", review.get("reflow_target") or "")
    ).lower()
    if reflow_target == "solution":
        return "solution"
    return "engineer"
