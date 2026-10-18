"""技术设计相关的 Pydantic Schema 定义。"""

from __future__ import annotations

import re
from typing import Any
from pydantic import BaseModel, Field, model_validator


class ServiceComponent(BaseModel):
    """服务组件。"""

    name: str = Field(..., description="服务名称")
    responsibility: str = Field(..., description="职责描述")
    tech_stack: list[str] = Field(default_factory=list, description="技术栈")
    related_feature_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def normalize_model_output(cls, value):
        if isinstance(value, dict) and isinstance(value.get("tech_stack"), str):
            value = dict(value)
            value["tech_stack"] = [x.strip() for x in value["tech_stack"].replace("+", ",").split(",") if x.strip()]
        return value


class DBTable(BaseModel):
    """数据库表设计。"""

    table_name: str = Field(..., description="表名")
    description: str = Field(..., description="表描述")
    columns: list[dict] = Field(default_factory=list, description="列定义列表, 每项包含 name/type/nullable/description")
    indexes: list[str] = Field(default_factory=list, description="索引描述")
    related_features: list[str] = Field(default_factory=list, description="覆盖的 PRD 功能模块名称")
    related_feature_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def normalize_table_name(cls, value):
        if not isinstance(value, dict):
            return value
        value = dict(value)
        if "table_name" not in value and "name" in value:
            value["table_name"] = value["name"]
        indexes = value.get("indexes")
        if isinstance(indexes, dict):
            indexes = [indexes]
        if isinstance(indexes, list):
            normalized = []
            for index in indexes:
                if isinstance(index, str):
                    normalized.append(index)
                elif isinstance(index, dict):
                    name = index.get("name") or index.get("index_name") or ""
                    columns = index.get("columns") or index.get("fields") or []
                    if isinstance(columns, str):
                        columns = [columns]
                    columns_text = ", ".join(str(column) for column in columns)
                    details = index.get("description") or index.get("purpose") or ""
                    parts = [str(name)] if name else []
                    if columns_text:
                        parts.append(f"columns: {columns_text}")
                    label = " — ".join(parts)
                    if details:
                        label = f"{label}: {details}" if label else str(details)
                    if label:
                        normalized.append(label)
                elif index is not None:
                    normalized.append(str(index))
            value["indexes"] = normalized
        elif isinstance(indexes, str):
            value["indexes"] = [indexes]
        return value


class DBSchema(BaseModel):
    """数据库 Schema 设计。"""

    database_type: str = Field("PostgreSQL", description="数据库类型")
    tables: list[DBTable] = Field(default_factory=list, description="表列表")
    relationships: list[str] = Field(default_factory=list, description="表间关系描述")

    @model_validator(mode="before")
    @classmethod
    def normalize_model_output(cls, value):
        """Flatten provider relationship objects into the canonical string list."""
        if not isinstance(value, dict):
            return value
        relationships = value.get("relationships")
        if isinstance(relationships, dict):
            relationships = [relationships]
        if isinstance(relationships, list):
            normalized = []
            for relationship in relationships:
                if isinstance(relationship, str):
                    normalized.append(relationship)
                elif isinstance(relationship, dict):
                    source = relationship.get("from") or relationship.get("source") or ""
                    target = relationship.get("to") or relationship.get("target") or ""
                    kind = relationship.get("type") or relationship.get("relationship") or ""
                    details = relationship.get("description") or relationship.get("details") or ""
                    endpoints = " -> ".join(str(part) for part in (source, target) if part)
                    label = f"{endpoints} ({kind})" if endpoints and kind else endpoints or str(kind)
                    if details:
                        label = f"{label}: {details}" if label else str(details)
                    if label:
                        normalized.append(label)
                elif relationship is not None:
                    normalized.append(str(relationship))
            value = dict(value)
            value["relationships"] = normalized
        elif isinstance(relationships, str):
            value = dict(value)
            value["relationships"] = [relationships]
        return value


class APIEndpoint(BaseModel):
    """API 端点设计。"""

    method: str = Field(..., description="HTTP 方法: GET / POST / PUT / DELETE")
    path: str = Field(..., description="端点路径")
    description: str = Field(..., description="端点描述")
    request_body: Any = Field("", description="请求体描述，可为字符串或 JSON 对象")
    response_body: Any = Field("", description="响应体描述，可为字符串或 JSON 对象")
    auth_required: bool = Field(True, description="是否需要认证")
    related_features: list[str] = Field(default_factory=list, description="覆盖的 PRD 功能模块名称")
    related_feature_ids: list[str] = Field(default_factory=list)


class TechRisk(BaseModel):
    """技术风险。"""

    risk: str = Field(..., description="风险描述")
    impact: str = Field("medium", description="影响程度: high / medium / low")
    mitigation: str = Field("", description="缓解措施")


class CodeScaffold(BaseModel):
    """代码骨架建议。"""

    directory_structure: Any = Field(default_factory=list, description="目录结构")
    key_files: list[Any] = Field(
        default_factory=list,
        description="关键文件列表, 每项包含 path / purpose / skeleton",
    )
    dependencies: list[str] = Field(default_factory=list, description="核心依赖")

    @model_validator(mode="before")
    @classmethod
    def normalize_model_output(cls, value):
        """Accept common provider shapes and store dependencies as displayable strings."""
        if not isinstance(value, dict):
            return value
        dependencies = value.get("dependencies")
        if isinstance(dependencies, dict):
            normalized: list[str] = []
            for group, items in dependencies.items():
                if isinstance(items, str):
                    entries = [item.strip() for item in re.split(r"[,;\n]+", items) if item.strip()]
                elif isinstance(items, dict):
                    entries = [f"{name} {version}".strip() for name, version in items.items()]
                elif isinstance(items, list):
                    entries = [str(item).strip() for item in items if str(item).strip()]
                elif items is None:
                    entries = []
                else:
                    entries = [str(items).strip()]
                normalized.extend(f"{group}: {entry}" for entry in entries)
            value = dict(value)
            value["dependencies"] = normalized
        elif isinstance(dependencies, str):
            value = dict(value)
            value["dependencies"] = [item.strip() for item in re.split(r"[,;\n]+", dependencies) if item.strip()]
        return value


class TechnicalDesign(BaseModel):
    """Engineer Agent 输出的技术设计方案。"""

    architecture_overview: str = Field(..., description="架构概述")
    architecture_style: str = Field("", description="架构风格（微服务 / 单体 / Serverless 等）")
    services: list[ServiceComponent] = Field(default_factory=list, description="服务组件列表")
    db_schema: DBSchema = Field(default_factory=DBSchema, description="数据库设计")
    api_endpoints: list[APIEndpoint] = Field(default_factory=list, description="API 端点列表")
    tech_risks: list[TechRisk] = Field(default_factory=list, description="技术风险列表")
    code_scaffold: CodeScaffold = Field(default_factory=CodeScaffold, description="代码骨架建议")
