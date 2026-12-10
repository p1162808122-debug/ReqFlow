"""Shared coverage checks for PRD feature to technical design mapping."""

from __future__ import annotations

from copy import deepcopy
import json
import re
from typing import Any

def is_client_only_design(
    prd: dict[str, Any] | None,
    design: dict[str, Any] | None,
) -> bool:
    """Return true only when the product explicitly rules out a backend."""
    prd = prd or {}
    design = design or {}
    text = json.dumps({
        "prd": prd,
        "architecture_style": design.get("architecture_style", ""),
        "architecture_overview": design.get("architecture_overview", ""),
    }, ensure_ascii=False).lower()
    without_server = ("不需要后端", "无需后端", "不需要服务端", "无需服务端")
    checked_text = text
    for marker in without_server:
        checked_text = checked_text.replace(marker, "")
    exclusions = (
        "需要后端", "必须有后端", "需要服务端", "必须使用服务端",
        "requires a backend", "backend required", "server required",
    )
    if any(marker in checked_text for marker in exclusions):
        return False
    explicit_client_only = (
        "零后端", "无后端", "纯前端", "仅前端", "无需后端", "不需要后端",
        "无需服务端", "不需要服务端", "无服务端", "不涉及服务端", "单机浏览器",
        "只在浏览器运行", "仅在浏览器", "client-only", "frontend-only", "no backend",
    )
    return any(marker in text for marker in explicit_client_only)


def normalize_client_only_design(
    prd: dict[str, Any] | None,
    design: dict[str, Any] | None,
) -> dict[str, Any]:
    """Keep browser modules, while removing server APIs and database placeholders."""
    normalized = deepcopy(design or {})
    if not is_client_only_design(prd, normalized):
        return normalized

    services = list(normalized.get("services") or [])
    service_names = {str(item.get("name", "")).strip().casefold() for item in services}
    for endpoint in normalized.get("api_endpoints") or []:
        method = str(endpoint.get("method", "")).upper()
        path = str(endpoint.get("path", ""))
        if method != "INTERNAL" and not path.startswith(("module://", "composable://", "component://")):
            continue
        name = path or str(endpoint.get("description", "前端模块"))[:60]
        if name.casefold() in service_names:
            continue
        services.append({
            "name": name,
            "responsibility": endpoint.get("description") or "浏览器内模块契约。",
            "tech_stack": ["browser", "local storage"],
            "related_feature_ids": list(endpoint.get("related_feature_ids") or []),
        })
        service_names.add(name.casefold())

    referenced = {
        str(feature_id)
        for service in services
        for feature_id in service.get("related_feature_ids") or []
    }
    for index, module in enumerate((prd or {}).get("feature_modules") or [], start=1):
        if not isinstance(module, dict):
            continue
        feature_id = str(module.get("feature_id") or "")
        if not feature_id or feature_id in referenced:
            continue
        name = str(module.get("name") or f"Feature {index}")
        services.append({
            "name": f"{name} UI module",
            "responsibility": f"在浏览器中实现“{name}”；按产品约束使用前端组件或本地存储。",
            "tech_stack": ["browser", "Vue"],
            "related_feature_ids": [feature_id],
        })
        referenced.add(feature_id)

    normalized["services"] = services
    normalized["api_endpoints"] = []
    db_schema = dict(normalized.get("db_schema") or {})
    db_schema["database_type"] = "不适用：浏览器本地存储"
    db_schema["tables"] = []
    db_schema["relationships"] = []
    normalized["db_schema"] = db_schema
    return normalized


def score_prd_tech_coverage(
    prd: dict[str, Any] | None,
    design: dict[str, Any] | None,
) -> float:
    """Estimate whether technical design covers PRD feature modules."""
    prd = prd or {}
    design = design or {}
    features = collect_feature_terms(prd)
    if not features:
        return 0.0

    items = (
        list(design.get("services") or [])
        + list(design.get("api_endpoints") or [])
        + list((design.get("db_schema") or {}).get("tables") or [])
    )
    design_text = normalize_text(json.dumps(design, ensure_ascii=False))
    covered = sum(1 for feature in features if _is_feature_covered(feature, items, design_text))
    return covered / len(features)


def score_api_feature_coverage(
    prd: dict[str, Any] | None,
    design: dict[str, Any] | None,
) -> float:
    """Estimate whether PRD feature modules are represented in API design."""
    if is_client_only_design(prd, design):
        return 1.0
    api_endpoints = list((design or {}).get("api_endpoints") or [])
    api_text = normalize_text(json.dumps(api_endpoints, ensure_ascii=False))
    return _score_items_coverage(prd, api_endpoints, api_text)


def score_db_feature_coverage(
    prd: dict[str, Any] | None,
    design: dict[str, Any] | None,
) -> float:
    """Estimate whether PRD feature modules are represented in DB schema."""
    if is_client_only_design(prd, design):
        return 1.0
    db_schema = (design or {}).get("db_schema") or {}
    tables = list(db_schema.get("tables") or [])
    db_text = normalize_text(json.dumps(db_schema, ensure_ascii=False))
    return _score_items_coverage(prd, tables, db_text)


def missing_feature_mappings(
    prd: dict[str, Any] | None,
    design: dict[str, Any] | None,
) -> dict[str, list[str]]:
    """Return feature module names missing API and/or DB representation."""
    if is_client_only_design(prd, design):
        return {"api": [], "db": []}
    features = collect_feature_terms(prd or {})
    api_endpoints = list((design or {}).get("api_endpoints") or [])
    db_schema = (design or {}).get("db_schema") or {}
    tables = list(db_schema.get("tables") or [])
    api_text = normalize_text(json.dumps(api_endpoints, ensure_ascii=False))
    db_text = normalize_text(json.dumps(db_schema, ensure_ascii=False))

    missing_api = []
    missing_db = []
    for feature in features:
        if not _is_feature_covered(feature, api_endpoints, api_text):
            missing_api.append(feature["name"])
        if not _is_feature_covered(feature, tables, db_text):
            missing_db.append(feature["name"])
    return {"api": missing_api, "db": missing_db}


def repair_feature_mappings(
    prd: dict[str, Any] | None,
    design: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Normalize client-only designs without injecting synthetic API/DB placeholders."""
    if is_client_only_design(prd, design):
        return normalize_client_only_design(prd, design), {"api": [], "db": []}
    return deepcopy(design or {}), {"api": [], "db": []}


def _score_items_coverage(
    prd: dict[str, Any] | None,
    items: list[dict[str, Any]],
    target_text: str,
) -> float:
    features = collect_feature_terms(prd or {})
    if not features:
        return 0.0
    covered = sum(1 for feature in features if _is_feature_covered(feature, items, target_text))
    return covered / len(features)


def score_feature_coverage(prd: dict[str, Any] | None, target_text: str) -> float:
    features = collect_feature_terms(prd or {})
    if not features:
        return 0.0
    covered = 0
    for feature in features:
        if terms_match(feature["terms"], target_text):
            covered += 1
    return covered / len(features)


def _referenced_feature_ids(items: list[dict[str, Any]]) -> set[str]:
    return {
        str(feature_id).strip()
        for item in items
        if isinstance(item, dict)
        for feature_id in (item.get("related_feature_ids") or [])
        if str(feature_id).strip()
    }


def _is_feature_covered(
    feature: dict[str, Any],
    items: list[dict[str, Any]],
    target_text: str,
) -> bool:
    """Prefer exact feature_id traceability; fall back to term match for legacy data."""
    if not items:
        return False
    feature_id = str(feature.get("feature_id") or "").strip()
    referenced = _referenced_feature_ids(items)
    if feature_id and referenced:
        return feature_id in referenced
    return terms_match(feature.get("terms") or [], target_text)


def collect_feature_terms(prd: dict[str, Any]) -> list[dict[str, Any]]:
    features = []
    for index, module in enumerate(prd.get("feature_modules") or [], start=1):
        if not isinstance(module, dict):
            continue
        name = str(module.get("name") or f"feature_{index}").strip()
        feature_id = str(module.get("feature_id") or "").strip()
        terms = []
        if module.get("name"):
            terms.append(str(module["name"]))
        if module.get("description"):
            terms.append(str(module["description"]))
        terms.extend(str(item) for item in module.get("sub_features") or [] if item)
        compact_terms = [term for term in terms if normalize_text(term)]
        if compact_terms or feature_id:
            features.append({"name": name, "feature_id": feature_id, "terms": compact_terms})
    return features


def terms_match(terms: list[str], text: str) -> bool:
    return any(term_appears(term, text) for term in terms)


def term_appears(term: str, text: str) -> bool:
    normalized = normalize_text(term)
    if not normalized:
        return False
    if normalized in text:
        return True
    tokens = [token for token in re.split(r"\s+", normalized) if len(token) >= 3]
    return bool(tokens) and any(token in text for token in tokens)


def normalize_text(value: str) -> str:
    value = value.lower()
    value = re.sub(r"[_\-_/|:;,.!?()\[\]{}\"']", " ", value)
    value = re.sub(r"[，。！？、；：）（【】《》“”‘’]", " ", value)
    return re.sub(r"\s+", " ", value).strip()
