from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.api import routes_task


@pytest.mark.asyncio
async def test_task_stats_buckets_every_status(monkeypatch):
    counts = {
        "completed": 12,
        "error": 25,
        "waiting_human": 1,
        "cancelled": 1,
        "running": 2,
        "queued": 3,
        "pausing": 1,
        "paused": 4,
    }
    monkeypatch.setattr(routes_task.repo_task, "count_tasks_by_status", AsyncMock(return_value=counts))

    stats = await routes_task.get_task_stats()

    assert stats["total"] == sum(counts.values())
    assert stats["completed"] == 12
    assert stats["running"] == 6  # running + queued + pausing
    assert stats["pending"] == 5  # waiting_human + paused
    assert stats["failed"] == 25
    assert stats["cancelled"] == 1
    assert stats["by_status"] == counts


@pytest.mark.asyncio
async def test_task_stats_handles_empty_table(monkeypatch):
    monkeypatch.setattr(routes_task.repo_task, "count_tasks_by_status", AsyncMock(return_value={}))

    stats = await routes_task.get_task_stats()

    assert stats["total"] == 0
    assert stats["completed"] == 0
    assert stats["running"] == 0 and stats["pending"] == 0 and stats["failed"] == 0


def _task(status: str = "paused") -> dict:
    return {
        "task_id": "task-test",
        "user_input": "Build a task tracker",
        "status": status,
        "current_node": "queued" if status == "paused" else "engineer",
        "state_snapshot": {"user_input": "Build a task tracker", "task_id": "task-test"},
        "provider_profile_id": None,
    }


@pytest.mark.parametrize("review_result", [None, {}, {"passed": False}, {"passed": "true"}])
@pytest.mark.asyncio
async def test_reviewer_approval_requires_an_explicit_pass(monkeypatch, review_result):
    task = _task("waiting_human")
    task["current_node"] = "reviewer"
    task["state_snapshot"]["review_result"] = review_result
    save_feedback = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "save_feedback", save_feedback)

    with pytest.raises(HTTPException) as error:
        await routes_task.submit_feedback(
            "task-test",
            routes_task.FeedbackRequest(approved=True, feedback="Approve delivery"),
        )

    assert error.value.status_code == 409
    save_feedback.assert_not_awaited()


@pytest.mark.asyncio
async def test_reviewer_approval_is_queued_when_quality_gate_passes(monkeypatch):
    task = _task("waiting_human")
    task["current_node"] = "reviewer"
    task["state_snapshot"]["review_result"] = {"passed": True}
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "save_feedback", AsyncMock())
    monkeypatch.setattr(routes_task.repo_task, "update_task", AsyncMock())
    monkeypatch.setattr(routes_task, "has_checkpoint", lambda _task_id: True)
    enqueue_resume = AsyncMock()
    monkeypatch.setattr(routes_task, "enqueue_resume", enqueue_resume)

    response = await routes_task.submit_feedback(
        "task-test",
        routes_task.FeedbackRequest(approved=True, feedback="Approve delivery"),
    )

    assert response["status"] == "queued"
    enqueue_resume.assert_awaited_once_with("task-test", {"approved": True, "feedback": "Approve delivery"})


@pytest.mark.asyncio
async def test_steer_on_paused_task_queues_checkpoint_resume(monkeypatch):
    task = _task("paused")
    update_task = AsyncMock()
    enqueue_resume = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "update_task", update_task)
    monkeypatch.setattr(routes_task.repo_chat, "find_duplicate_steer", AsyncMock(return_value=None))
    monkeypatch.setattr(routes_task.repo_chat, "add_steer", AsyncMock(return_value={"instruction_id": "steer-1", "status": "pending"}))
    monkeypatch.setattr(routes_task.repo_chat, "add_message", AsyncMock())
    monkeypatch.setattr(routes_task, "has_checkpoint", lambda _: True)
    monkeypatch.setattr(routes_task, "enqueue_resume", enqueue_resume)

    response = await routes_task.steer_task("task-test", routes_task.SteerRequest(content="Add audit fields", target_node="engineer"))

    assert response["status"] == "pending"
    update_task.assert_awaited_once_with("task-test", status="queued", current_node="queued", control_requested="")
    enqueue_resume.assert_awaited_once_with("task-test", {})


@pytest.mark.asyncio
async def test_steer_on_task_paused_before_first_checkpoint_starts_from_initial_state(monkeypatch):
    task = _task("paused")
    update_task = AsyncMock()
    enqueue_start = AsyncMock()
    enqueue_resume = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "update_task", update_task)
    monkeypatch.setattr(routes_task.repo_chat, "find_duplicate_steer", AsyncMock(return_value=None))
    monkeypatch.setattr(routes_task.repo_chat, "add_steer", AsyncMock(return_value={"instruction_id": "steer-early", "status": "pending"}))
    monkeypatch.setattr(routes_task.repo_chat, "add_message", AsyncMock())
    monkeypatch.setattr(routes_task, "has_checkpoint", lambda _: False)
    monkeypatch.setattr(routes_task, "enqueue_start", enqueue_start)
    monkeypatch.setattr(routes_task, "enqueue_resume", enqueue_resume)

    await routes_task.steer_task("task-test", routes_task.SteerRequest(content="Add audit fields", target_node="engineer"))

    enqueue_start.assert_awaited_once_with("task-test", task["state_snapshot"])
    enqueue_resume.assert_not_awaited()


@pytest.mark.asyncio
async def test_applied_steer_retry_does_not_create_or_queue_a_second_instruction(monkeypatch):
    task = _task("completed")
    duplicate = {"instruction_id": "steer-1", "status": "applied", "content": "Add audit fields", "target_node": "engineer"}
    add_steer = AsyncMock()
    enqueue_resume = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_chat, "find_duplicate_steer", AsyncMock(return_value=duplicate))
    monkeypatch.setattr(routes_task.repo_chat, "add_steer", add_steer)
    monkeypatch.setattr(routes_task, "enqueue_resume", enqueue_resume)

    response = await routes_task.steer_task("task-test", routes_task.SteerRequest(content="Add audit fields", target_node="engineer"))

    assert response["instruction_id"] == "steer-1"
    assert response["message"] == "This steer instruction is already applied."
    add_steer.assert_not_awaited()
    enqueue_resume.assert_not_awaited()


@pytest.mark.asyncio
async def test_repeated_resume_while_active_is_idempotent(monkeypatch):
    task = _task("running")
    enqueue_resume = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task, "enqueue_resume", enqueue_resume)

    response = await routes_task.resume_task("task-test")

    assert response == {"task_id": "task-test", "status": "running", "message": "Task is already active."}
    enqueue_resume.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancel_is_allowed_while_task_is_reaching_pause_checkpoint(monkeypatch):
    task = _task("pausing")
    update_task = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "update_task", update_task)

    response = await routes_task.cancel_task("task-test")

    assert response == {"task_id": "task-test", "status": "cancelled"}
    update_task.assert_awaited_once_with("task-test", status="cancelled", control_requested="cancel")


@pytest.mark.asyncio
async def test_running_pause_reports_pausing_until_safe_checkpoint(monkeypatch):
    task = _task("running")
    update_task = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "update_task", update_task)

    response = await routes_task.pause_task("task-test")

    assert response == {"task_id": "task-test", "status": "pausing"}
    update_task.assert_awaited_once_with("task-test", status="pausing", control_requested="pause")


@pytest.mark.asyncio
async def test_resume_without_checkpoint_restarts_from_saved_initial_state(monkeypatch):
    task = _task("paused")
    update_task = AsyncMock()
    enqueue_start = AsyncMock()
    enqueue_resume = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "update_task", update_task)
    monkeypatch.setattr(routes_task, "has_checkpoint", lambda _: False)
    monkeypatch.setattr(routes_task, "enqueue_start", enqueue_start)
    monkeypatch.setattr(routes_task, "enqueue_resume", enqueue_resume)

    response = await routes_task.resume_task("task-test")

    assert response["status"] == "queued"
    enqueue_start.assert_awaited_once_with("task-test", task["state_snapshot"])
    enqueue_resume.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_task_removes_task_output_and_reports_cleanup(monkeypatch, tmp_path):
    task = _task("completed")
    output_root = tmp_path / "output"
    task_output = output_root / "task-test"
    task_output.mkdir(parents=True)
    (task_output / "deliverable.md").write_text("test output", encoding="utf-8")

    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "delete_task", AsyncMock(return_value=True))
    monkeypatch.setattr(routes_task, "get_settings", lambda: type("Settings", (), {"output_dir": output_root})())
    monkeypatch.setattr(routes_task, "get_checkpointer", lambda: type("Checkpointer", (), {"delete_thread": lambda self, task_id: None})())
    monkeypatch.setattr(routes_task, "delete_task_memories_sync", lambda _task_id: 0)

    response = await routes_task.delete_task_endpoint("task-test")

    assert response == {
        "task_id": "task-test",
        "deleted": True,
        "checkpoint_deleted": True,
        "outputs_deleted": True,
        "memories_deleted": True,
    }
    assert not task_output.exists()


@pytest.mark.asyncio
async def test_delete_task_does_not_follow_output_symlink(monkeypatch, tmp_path):
    task = _task("completed")
    output_root = tmp_path / "output"
    output_root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep", encoding="utf-8")
    (output_root / "task-test").symlink_to(outside, target_is_directory=True)

    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "delete_task", AsyncMock(return_value=True))
    monkeypatch.setattr(routes_task, "get_settings", lambda: type("Settings", (), {"output_dir": output_root})())
    monkeypatch.setattr(routes_task, "get_checkpointer", lambda: type("Checkpointer", (), {"delete_thread": lambda self, task_id: None})())
    monkeypatch.setattr(routes_task, "delete_task_memories_sync", lambda _task_id: 0)

    response = await routes_task.delete_task_endpoint("task-test")

    assert response["outputs_deleted"] is True
    assert response["checkpoint_deleted"] is True
    assert not (output_root / "task-test").exists()
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "keep"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["queued", "running", "pausing", "resuming"])
async def test_delete_task_rejects_active_work(status, monkeypatch):
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=_task(status)))
    delete_task = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "delete_task", delete_task)

    with pytest.raises(HTTPException) as error:
        await routes_task.delete_task_endpoint("task-test")

    assert error.value.status_code == 409
    delete_task.assert_not_awaited()


@pytest.mark.asyncio
async def test_steer_during_pausing_supersedes_pause_without_duplicate_worker_job(monkeypatch):
    task = _task("pausing")
    update_task = AsyncMock()
    enqueue_resume = AsyncMock()
    monkeypatch.setattr(routes_task.repo_task, "get_task", AsyncMock(return_value=task))
    monkeypatch.setattr(routes_task.repo_task, "update_task", update_task)
    monkeypatch.setattr(routes_task.repo_chat, "find_duplicate_steer", AsyncMock(return_value=None))
    monkeypatch.setattr(routes_task.repo_chat, "add_steer", AsyncMock(return_value={"instruction_id": "steer-2", "status": "pending"}))
    monkeypatch.setattr(routes_task.repo_chat, "add_message", AsyncMock())
    monkeypatch.setattr(routes_task, "enqueue_resume", enqueue_resume)

    await routes_task.steer_task("task-test", routes_task.SteerRequest(content="Require tenant isolation", target_node="engineer"))

    update_task.assert_awaited_once_with("task-test", control_requested="steer")
    enqueue_resume.assert_not_awaited()
