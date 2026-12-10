from __future__ import annotations

import re
import hashlib
from difflib import SequenceMatcher
from dataclasses import dataclass, field
from typing import Any, Callable, TypeVar


@dataclass
class ValidationReport:
    passed: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


T = TypeVar("T")


def repair_until_valid(
    value: T,
    validator: Callable[[T], ValidationReport],
    repair: Callable[[list[str]], T],
    *,
    max_attempts: int,
) -> tuple[T, ValidationReport, int]:
    """Retry semantic validation with the exact errors, within a fixed budget."""
    report = validator(value)
    attempts = 0
    while not report.passed and attempts < max(0, max_attempts):
        attempts += 1
        value = repair(report.errors)
        report = validator(value)
    return value, report, attempts


def feature_ids(requirement: dict) -> list[str]:
    used: set[str] = set()
    result: list[str] = []
    for item in requirement.get("core_features") or []:
        text = item if isinstance(item, str) else str(item.get("name", "feature"))
        slug = re.sub(r"[^a-z0-9]+", ".", text.lower()).strip(".")
        if not slug or slug == "feature":
            digest = hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:10]
            slug = f"f.{digest}"
        base = f"feature.{slug[:48]}"
        value = base
        n = 2
        while value in used:
            value = f"{base}.{n}"; n += 1
        used.add(value); result.append(value)
    return result


def synchronize_prd_feature_ids(prd: dict, requirement: dict) -> dict:
    """Use one stable feature ID set in the clarified requirements and PRD."""
    core_features = requirement.get("core_features") or []
    core_names = [
        str(item.get("name", "feature")) if isinstance(item, dict) else str(item)
        for item in core_features
    ]
    core_ids = feature_ids({"core_features": core_names})
    modules = [item for item in prd.get("feature_modules") or [] if isinstance(item, dict)]
    available = list(zip(core_names, core_ids))
    used_ids: set[str] = set()
    mappings: list[dict[str, str]] = []

    for module in modules:
        name = str(module.get("name") or "feature").strip()
        terms = [name, str(module.get("description") or "")]
        best_index = -1
        best_score = 0.0
        for index, (core_name, _) in enumerate(available):
            score = max(_feature_name_similarity(core_name, term) for term in terms if term)
            if score > best_score:
                best_index, best_score = index, score

        source_name = ""
        if best_index >= 0 and best_score >= 0.28:
            source_name, feature_id = available.pop(best_index)
        else:
            feature_id = feature_ids({"core_features": [name]})[0]
            source_name = name

        if feature_id in used_ids:
            feature_id = feature_ids({"core_features": [f"{name} {len(used_ids) + 1}"]})[0]
            source_name = name
        used_ids.add(feature_id)
        module["feature_id"] = feature_id
        mappings.append({"feature": name, "feature_id": feature_id, "source_feature": source_name})

    # The normalized requirements become the shared traceability vocabulary
    # for Engineer and Reviewer; the mapping keeps the Planner wording visible.
    requirement["core_features"] = [
        {"name": item["feature"], "feature_id": item["feature_id"]}
        for item in mappings
    ]
    requirement["feature_ids"] = [item["feature_id"] for item in mappings]
    requirement["feature_id_map"] = mappings
    return prd


def _feature_name_similarity(left: str, right: str) -> float:
    left_norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", left.lower())
    right_norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", right.lower())
    if not left_norm or not right_norm:
        return 0.0
    if left_norm == right_norm or left_norm in right_norm or right_norm in left_norm:
        return 1.0
    return SequenceMatcher(None, left_norm, right_norm).ratio()


def validate_prd(prd: dict, requirement: dict) -> ValidationReport:
    errors: list[str] = []
    if not str(prd.get("product_name", "")).strip(): errors.append("product_name is required")
    if not str(prd.get("positioning", "")).strip(): errors.append("positioning is required")
    modules = prd.get("feature_modules") or []
    names = [str(x.get("name", "")).strip() for x in modules]
    ids = [str(x.get("feature_id", "")).strip() for x in modules]
    if not modules: errors.append("at least one feature module is required")
    if len(names) != len(set(names)): errors.append("feature module names must be unique")
    if any(not value for value in ids): errors.append("every feature module needs a stable feature_id")
    if len(ids) != len(set(ids)): errors.append("feature module IDs must be unique")
    for item in modules:
        if item.get("priority") in {"P0", "P1"} and not str(item.get("description", "")).strip(): errors.append(f"priority feature {item.get('name')} has no description")
    if not prd.get("user_stories"): errors.append("user_stories cannot be empty")
    categories = {str(x.get("category", "")).lower() for x in prd.get("non_functional_requirements") or []}
    for required in ("性能", "安全", "可用性"):
        if not any(required in item for item in categories): errors.append(f"missing non-functional category: {required}")
    if not any(str(x).strip() for x in prd.get("success_metrics") or []): errors.append("success_metrics cannot be empty")
    return ValidationReport(not errors, errors, metrics={"feature_count": len(modules)})


def validate_engineer(design: dict, prd: dict, required_ids: list[str] | None = None) -> ValidationReport:
    required_ids = required_ids or [str(x.get("feature_id")) for x in prd.get("feature_modules") or [] if x.get("feature_id")]
    errors: list[str] = []
    warnings: list[str] = []
    endpoints = design.get("api_endpoints") or []
    tables = (design.get("db_schema") or {}).get("tables") or []
    services = design.get("services") or []
    # Imported at call time to keep the shared coverage module independent of
    # this schema validator during module initialization.
    from app.harness.coverage import is_client_only_design
    client_only = is_client_only_design(prd, design)
    service_ids = {
        str(feature_id)
        for item in services
        for feature_id in item.get("related_feature_ids") or []
    }
    api_ids = {
        str(feature_id)
        for item in endpoints
        for feature_id in item.get("related_feature_ids") or []
    }
    data_ids = {
        str(feature_id)
        for item in tables
        for feature_id in item.get("related_feature_ids") or []
    }
    if client_only:
        if endpoints:
            errors.append("client-only design must not contain server API endpoints")
        if tables:
            errors.append("client-only design must not contain server database tables")
    else:
        if len({(x.get("method"), x.get("path")) for x in endpoints}) != len(endpoints): errors.append("duplicate API method/path")
        if len({x.get("table_name") for x in tables}) != len(tables): errors.append("duplicate database table")
        for endpoint in endpoints:
            if endpoint.get("method") not in {"GET", "POST", "PUT", "PATCH", "DELETE"} or not str(endpoint.get("path", "")).startswith("/"): errors.append(f"invalid API endpoint: {endpoint.get('path')}")
        for table in tables:
            column_names = {str(x.get("name", "")).lower() for x in table.get("columns") or []}
            if "id" not in column_names: errors.append(f"table {table.get('table_name')} missing id column")
            if not any("created" in name for name in column_names): errors.append(f"table {table.get('table_name')} missing created_at column")
    referenced = set()
    for item in services + endpoints + tables:
        referenced.update(item.get("related_feature_ids") or [])
    unknown = referenced - set(required_ids)
    if unknown: errors.append(f"unknown feature ids: {', '.join(sorted(unknown))}")
    missing = set(required_ids) - referenced
    if missing: errors.append(f"features missing technical mapping: {', '.join(sorted(missing))}")
    priority_features = [
        item for item in prd.get("feature_modules") or []
        if str(item.get("priority", "P1")).upper() in {"P0", "P1"}
    ]
    for item in priority_features:
        feature_id = str(item.get("feature_id") or "")
        name = str(item.get("name") or feature_id or "Unnamed feature")
        if not feature_id:
            continue
        if feature_id not in service_ids:
            errors.append(f"priority feature {name} has no service mapping")
        if not client_only:
            if feature_id not in api_ids:
                warnings.append(f"priority feature {name} has no API mapping")
            if feature_id not in data_ids:
                warnings.append(f"priority feature {name} has no database mapping")
    # Budget drift guard: prompts cap the design at ~24 endpoints / 12 tables;
    # warn when the design grows past it so endpoint-piling cannot mask gaps.
    if not client_only:
        if len(endpoints) > 24:
            warnings.append(f"api_endpoints count {len(endpoints)} exceeds design budget of 24")
        if len(tables) > 12:
            warnings.append(f"db_schema tables count {len(tables)} exceeds design budget of 12")
    return ValidationReport(passed=not errors, errors=errors, warnings=warnings, metrics={"api_count": len(endpoints), "table_count": len(tables), "service_count": len(services), "mapped_features": len(referenced & set(required_ids)), "priority_feature_count": len(priority_features), "architecture_scope": "client_only" if client_only else "service_api_db"})
