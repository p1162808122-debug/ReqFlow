"""需求相关的 Pydantic Schema 定义。"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class UserRequirement(BaseModel):
    """用户原始需求输入。"""

    raw_input: str = Field(..., description="用户原始自然语言需求")
    domain: Optional[str] = Field(None, description="业务领域提示（可选）")
    constraints: Optional[str] = Field(None, description="用户明确给出的约束条件")


class ClarificationQuestion(BaseModel):
    """单条结构化待澄清问题（供前端渲染可点击选项）。"""

    question: str = Field(..., description="单一明确的待澄清问题")
    options: list[str] = Field(
        default_factory=list,
        description="2-4个简短具体的可选项（不要包含“其他”）",
    )
    allow_multiple: bool = Field(
        False,
        description="是否允许用户多选（互斥选择为 false，可组合项为 true）",
    )
    recommended_option: str = Field(
        "",
        description="推荐默认选项，必须与 options 中某一项完全一致；无明确推荐时留空",
    )


class ClarifiedRequirement(BaseModel):
    """Planner 输出的需求澄清结果。"""

    goal: str = Field(..., description="项目目标")
    constraints: list[str] = Field(default_factory=list, description="约束条件")
    target_audience: str = Field("", description="目标受众")
    core_features: list[str] = Field(default_factory=list, description="核心功能列表")
    open_questions: list[ClarificationQuestion] = Field(
        default_factory=list,
        description="结构化待澄清问题列表",
    )
    assumptions: list[str] = Field(default_factory=list, description="假设条件")
    priority: str = Field("medium", description="需求优先级: high / medium / low")
    alternatives: list[dict] = Field(
        default_factory=list,
        description="1-2个备选策略简述，每个含 goal/architecture_hint/core_features/tradeoff_note",
    )

    @property
    def needs_clarification(self) -> bool:
        """判断是否需要人工澄清：存在待澄清问题或核心功能为空。"""
        return len(self.open_questions) > 0 or len(self.core_features) == 0
