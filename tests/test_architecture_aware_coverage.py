from app.harness.validation import feature_ids, synchronize_prd_feature_ids, validate_engineer
from app.tools.coverage_metrics import (
    is_client_only_design,
    missing_feature_mappings,
    normalize_client_only_design,
    repair_feature_mappings,
    score_api_feature_coverage,
    score_db_feature_coverage,
)


def test_chinese_features_receive_stable_distinct_ids():
    features = ["新增待办", "编辑待办", "本地持久化"]

    first = feature_ids({"core_features": features})
    second = feature_ids({"core_features": features})

    assert first == second
    assert len(first) == len(set(first)) == 3
    assert all(value.startswith("feature.f.") for value in first)


def test_solution_ids_are_synchronized_with_planner_features():
    requirement = {
        "core_features": [
            {"name": "新增待办任务", "feature_id": "feature.feature"},
            {"name": "编辑待办", "feature_id": "feature.feature.2"},
        ]
    }
    prd = {
        "feature_modules": [
            {"name": "新增待办", "description": "用户新增一项待办"},
            {"name": "编辑待办", "description": "修改已有待办内容"},
            {"name": "本地持久化", "description": "刷新页面后保留本地数据"},
        ]
    }

    result = synchronize_prd_feature_ids(prd, requirement)

    ids = [item["feature_id"] for item in result["feature_modules"]]
    assert len(ids) == len(set(ids)) == 3
    assert requirement["feature_ids"] == ids
    assert [item["feature_id"] for item in requirement["core_features"]] == ids
    assert requirement["feature_id_map"][0]["source_feature"] == "新增待办任务"


def test_client_only_products_do_not_require_server_api_or_database_mappings():
    prd = {
        "positioning": "纯前端单机浏览器应用，零后端，数据只保存在 localStorage。",
        "feature_modules": [
            {"name": "新增待办", "feature_id": "feature.todo.create"},
            {"name": "本地持久化", "feature_id": "feature.storage.local"},
        ],
    }
    generated = {
        "architecture_style": "Vue SPA + localStorage",
        "architecture_overview": "纯前端零后端，无服务端接口。",
        "services": [{
            "name": "TodoApp",
            "responsibility": "浏览器中的待办界面与状态管理",
            "tech_stack": ["Vue", "localStorage"],
            "related_feature_ids": ["feature.todo.create", "feature.storage.local"],
        }],
        "api_endpoints": [
            {"method": "INTERNAL", "path": "composable://useTodos", "description": "浏览器待办模块", "related_feature_ids": ["feature.todo.create"]},
        ],
        "db_schema": {"database_type": "PostgreSQL", "tables": [{"table_name": "todo_items", "columns": []}], "relationships": []},
    }

    assert is_client_only_design(prd, generated)
    normalized = normalize_client_only_design(prd, generated)
    assert normalized["api_endpoints"] == []
    assert normalized["db_schema"]["tables"] == []
    assert normalized["db_schema"]["database_type"].startswith("不适用")
    assert any(item["name"] == "composable://useTodos" for item in normalized["services"])
    assert validate_engineer(normalized, prd).passed
    assert missing_feature_mappings(prd, normalized) == {"api": [], "db": []}
    assert score_api_feature_coverage(prd, normalized) == 1.0
    assert score_db_feature_coverage(prd, normalized) == 1.0


def test_client_only_normalization_does_not_create_placeholder_endpoints_or_tables():
    prd = {
        "positioning": "No backend; the app runs only in the browser.",
        "feature_modules": [{"name": "Todo list", "feature_id": "feature.todo.list"}],
    }
    design, added = repair_feature_mappings(prd, {"services": [], "api_endpoints": [], "db_schema": {}})

    assert design["api_endpoints"] == []
    assert design["db_schema"]["tables"] == []
    assert added == {"api": [], "db": []}
    assert design["services"][0]["related_feature_ids"] == ["feature.todo.list"]


def test_backend_requirement_overrides_local_storage_mention():
    prd = {
        "positioning": "The service needs a backend and database; localStorage is only a browser cache.",
        "feature_modules": [],
    }

    assert not is_client_only_design(prd, {})


def test_priority_feature_missing_api_or_db_is_warning_not_error():
    prd = {
        "positioning": "需要后端和数据库的订单服务",
        "feature_modules": [{
            "name": "创建订单",
            "priority": "P0",
            "feature_id": "feature.order.create",
        }],
    }
    no_service_design = {
        "services": [],
        "api_endpoints": [{
            "method": "POST", "path": "/orders", "related_feature_ids": ["feature.order.create"]
        }],
        "db_schema": {"tables": []},
    }
    no_service_report = validate_engineer(no_service_design, prd)
    assert not no_service_report.passed
    assert "priority feature 创建订单 has no service mapping" in no_service_report.errors

    design = {
        "services": [{"name": "OrderService", "related_feature_ids": ["feature.order.create"]}],
        "api_endpoints": [],
        "db_schema": {"tables": []},
    }

    report = validate_engineer(design, prd)

    assert report.passed
    assert "priority feature 创建订单 has no API mapping" in report.warnings
    assert "priority feature 创建订单 has no database mapping" in report.warnings
    assert "priority feature 创建订单 has no API mapping" not in report.errors
    assert "priority feature 创建订单 has no database mapping" not in report.errors

    design["api_endpoints"] = [{
        "method": "POST", "path": "/orders", "related_feature_ids": ["feature.order.create"]
    }]
    design["db_schema"]["tables"] = [{
        "table_name": "orders",
        "columns": [{"name": "id"}, {"name": "created_at"}],
        "related_feature_ids": ["feature.order.create"],
    }]

    full_report = validate_engineer(design, prd)
    assert full_report.passed
    assert full_report.warnings == []
