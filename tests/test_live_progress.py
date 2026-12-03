"""Tests for in-memory live task node progress tracking."""

from __future__ import annotations

import threading
from unittest.mock import AsyncMock

import pytest

from app.api import routes_task
from app.core import observability, task_queue


def _running_task(
    *,
    task_id: str = "task-live",
    status: str = "running",
    current_node: str = "queued",
    reflow_count: int = 0,
    metrics: dict | None = None,
) -> dict:
    return {
        "task_id": task_id,
        "user_input": "Build an English sentence analyzer",
        "status": status,
        "current_node": current_node,
        "reflow_count": reflow_count,
        "provider_profile_id": None,
        "state_snapshot": {
            "task_id": task_id,
            "user_input": "Build an English sentence analyzer",
            "metadata": {"metrics": dict(metrics or {})},
        },
    }


def test_trace_node_ignores_unregistered_and_missing_task_id():
    state_without_id = {"metadata": {"metrics": {}}}
    result_no_id = observability.trace_node("planner")(lambda _s: {"ok": True})(state_without_id)
    assert result_no_id["ok"] is True
    assert observability.get_task_progress("") is None

    unregistered = {"task_id": "task-unregistered", "metadata": {"metrics": {}}}
    observability.trace_node("planner")(lambda _s: {"ok": True})(unregistered)
    assert observability.get_task_progress("task-unregistered") is None


def test_trace_node_updates_registered_active_node_and_reflow_count():
    task_id = "task-registered"
    observability.begin_task_progress(task_id, current_node="", reflow_count=0)
    try:
        observed_during_node = {}

        def fake_reviewer(_state):
            observed_during_node.update(observability.get_task_progress(task_id) or {})
            return {"reflow_count": 2, "current_node": "reviewer"}

        observability.trace_node("reviewer")(fake_reviewer)(
            {"task_id": task_id, "reflow_count": 1, "metadata": {"metrics": {}}}
        )

        assert observed_during_node == {"current_node": "reviewer", "reflow_count": 1}
        assert observability.get_task_progress(task_id) == {
            "current_node": "reviewer",
            "reflow_count": 2,
        }
    finally:
        observability.clear_task_progress(task_id)

    assert observability.get_task_progress(task_id) is None


@pytest.mark.asyncio
async def test_get_task_status_uses_live_progress_while_running_without_db_write(monkeypatch):
    task_id = "task-live-poll"
    task = _running_task(task_id=task_id, status="running", current_node="queued", reflow_count=0)
    update_task = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "update_task", update_task)
    monkeypatch.setattr(
        routes_task,
        "get_graph",
        lambda: type("Graph", (), {"get_state": lambda self, _cfg: None})(),
    )
    monkeypatch.setattr(routes_task, "has_checkpoint", lambda _tid: True)

    observability.begin_task_progress(task_id, current_node="", reflow_count=0)
    observability.update_task_progress(task_id, current_node="engineer", reflow_count=1)
    try:
        response = await routes_task.get_task_status(task_id)
    finally:
        observability.clear_task_progress(task_id)

    assert response.current_node == "engineer"
    assert response.reflow_count == 1
    assert response.metrics["checkpoint_recovered"] is True
    assert response.metrics["state_persistence_coverage"] == 1.0
    update_task.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_task_status_ignores_live_progress_when_waiting_human_and_skips_redundant_write(
    monkeypatch,
):
    task_id = "task-waiting-approval"
    task = _running_task(
        task_id=task_id,
        status="waiting_human",
        current_node="reviewer",
        reflow_count=1,
        metrics={"checkpoint_recovered": True, "state_persistence_coverage": 1.0},
    )
    update_task = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "update_task", update_task)
    monkeypatch.setattr(
        routes_task,
        "get_graph",
        lambda: type("Graph", (), {"get_state": lambda self, _cfg: None})(),
    )
    monkeypatch.setattr(routes_task, "has_checkpoint", lambda _tid: True)

    observability.begin_task_progress(task_id, current_node="human_approval", reflow_count=2)
    try:
        response = await routes_task.get_task_status(task_id)
    finally:
        observability.clear_task_progress(task_id)

    assert response.current_node == "reviewer"
    assert response.reflow_count == 1
    update_task.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_job_tracks_live_node_and_clears_only_after_final_update(monkeypatch):
    task_id = "task-worker-ok"
    task = _running_task(task_id=task_id, status="queued", current_node="queued")
    update_calls: list[dict] = []
    progress_seen_during_invoke: list[dict | None] = []
    progress_active_at_final_update: list[dict | None] = []

    async def fake_update_task(tid: str, **kwargs):
        update_calls.append({"task_id": tid, **kwargs})
        if kwargs.get("status") == "completed":
            progress_active_at_final_update.append(observability.get_task_progress(tid))

    class FakeGraph:
        def invoke(self, payload, _config):
            assert threading.current_thread() is not threading.main_thread()

            @observability.trace_node("planner")
            def planner(_state):
                progress_seen_during_invoke.append(observability.get_task_progress(task_id))
                return {"current_node": "planner"}

            @observability.trace_node("solution")
            def solution(_state):
                progress_seen_during_invoke.append(observability.get_task_progress(task_id))
                return {"current_node": "solution", "reflow_count": 0}

            state = dict(payload)
            state.update(planner(state))
            state.update(solution(state))
            return state

    monkeypatch.setattr(task_queue.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(task_queue.repo_task, "update_task", fake_update_task)
    monkeypatch.setattr(task_queue.repo_chat, "pending_steers", AsyncMock(return_value=[]))
    monkeypatch.setattr(task_queue, "get_graph", lambda: FakeGraph())

    job = task_queue.WorkflowJob(task_id=task_id, payload={"task_id": task_id, "user_input": "demo"})
    await task_queue._run_job(job)

    assert progress_seen_during_invoke == [
        {"current_node": "planner", "reflow_count": 0},
        {"current_node": "solution", "reflow_count": 0},
    ]
    assert progress_active_at_final_update == [{"current_node": "solution", "reflow_count": 0}]
    assert observability.get_task_progress(task_id) is None
    assert any(call.get("status") == "completed" and call.get("current_node") == "solution" for call in update_calls)


@pytest.mark.asyncio
async def test_run_job_records_failing_node_and_clears_progress_on_error(monkeypatch):
    task_id = "task-worker-err"
    task = _running_task(task_id=task_id, status="queued", current_node="queued")
    update_calls: list[dict] = []

    async def fake_update_task(tid: str, **kwargs):
        update_calls.append({"task_id": tid, **kwargs})

    class FailingGraph:
        def invoke(self, payload, _config):
            @observability.trace_node("engineer")
            def broken_engineer(_state):
                raise RuntimeError("LLM timeout")

            broken_engineer(dict(payload))

    monkeypatch.setattr(task_queue.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(task_queue.repo_task, "update_task", fake_update_task)
    monkeypatch.setattr(task_queue, "get_graph", lambda: FailingGraph())

    job = task_queue.WorkflowJob(task_id=task_id, payload={"task_id": task_id, "user_input": "demo"})
    await task_queue._run_job(job)

    assert observability.get_task_progress(task_id) is None
    error_updates = [call for call in update_calls if call.get("status") == "error"]
    assert len(error_updates) == 1
    assert error_updates[0]["current_node"] == "engineer"
    assert error_updates[0]["state_snapshot"]["error_message"] == "LLM timeout"
