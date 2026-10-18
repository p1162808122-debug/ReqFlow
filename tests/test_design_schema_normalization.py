from app.schemas.design import CodeScaffold, DBTable, DBSchema


def test_code_scaffold_normalizes_grouped_provider_dependency_shape():
    scaffold = CodeScaffold.model_validate({
        "dependencies": {
            "server": ["express", "better-sqlite3"],
            "client": ["react", "vite"],
        }
    })

    assert scaffold.dependencies == [
        "server: express",
        "server: better-sqlite3",
        "client: react",
        "client: vite",
    ]


def test_code_scaffold_normalizes_dependency_string():
    scaffold = CodeScaffold.model_validate({"dependencies": "fastapi, sqlalchemy\nuvicorn"})

    assert scaffold.dependencies == ["fastapi", "sqlalchemy", "uvicorn"]


def test_code_scaffold_preserves_dependency_array():
    scaffold = CodeScaffold.model_validate({"dependencies": ["fastapi", "sqlalchemy"]})

    assert scaffold.dependencies == ["fastapi", "sqlalchemy"]


def test_db_schema_normalizes_relationship_objects():
    schema = DBSchema.model_validate({
        "relationships": [
            {"from": "tasks", "to": "documents", "type": "reference", "description": "linked by task id"},
            "users.id -> tasks.assignee_id",
        ]
    })

    assert schema.relationships == [
        "tasks -> documents (reference): linked by task id",
        "users.id -> tasks.assignee_id",
    ]


def test_db_table_normalizes_index_objects():
    table = DBTable.model_validate({
        "name": "tasks",
        "description": "Task records",
        "indexes": [
            {"name": "idx_tasks_created_at", "columns": ["created_at"], "description": "sort newest first"},
            "idx_tasks_status",
        ],
    })

    assert table.table_name == "tasks"
    assert table.indexes == [
        "idx_tasks_created_at — columns: created_at: sort newest first",
        "idx_tasks_status",
    ]
