from app.core.steer_audit import merge_steer_history, summarize_steer_changes


def test_merge_steer_history_preserves_applied_status_from_persistent_snapshot():
    current = [{
        "instruction_id": "steer-1",
        "content": "Add audit fields",
        "status": "pending",
        "artifact_changed": True,
        "changed_areas": ["technical_design"],
    }]
    previous = [{
        "instruction_id": "steer-1",
        "content": "Add audit fields",
        "status": "applied",
        "applied_at": "2026-10-14T15:00:00+00:00",
        "checkpoint_node": "solution",
        "before_artifact_hashes": {"technical_design": "before"},
    }]

    merged = merge_steer_history(current, previous)

    assert merged == [{
        "instruction_id": "steer-1",
        "content": "Add audit fields",
        "status": "applied",
        "applied_at": "2026-10-14T15:00:00+00:00",
        "checkpoint_node": "solution",
        "before_artifact_hashes": {"technical_design": "before"},
        "artifact_changed": True,
        "changed_areas": ["technical_design"],
    }]

    summarized = summarize_steer_changes(merged, {"technical_design": {"audit": ["created_at"]}})
    assert summarized[0]["status"] == "applied"
    assert summarized[0]["artifact_changed"] is True


def test_merge_steer_history_retains_prior_items_missing_from_graph_state():
    prior = [{"instruction_id": "steer-1", "content": "Add audit fields", "status": "applied"}]

    assert merge_steer_history([], prior) == prior
