"""FastAPI task routes with async queue and checkpoint-aware resume."""

from __future__ import annotations

import shutil
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import get_settings
from app.core.logger import logger
from app.core.observability import extract_metrics, get_task_progress, merge_task_metric
from app.core.task_queue import enqueue_resume, enqueue_start, make_config
from app.graph.builder import get_graph
from app.graph.checkpoints import has_checkpoint, get_checkpointer
from app.storage import repo_task
from app.tools.export_tool import export_deliverable
from app.agents.orchestrator_agent import build_user_manual
from app.core.llm import get_llm_for_profile, get_llm
from app.storage import repo_chat, repo_provider
from app.storage.repo_memory import delete_task_memories_sync, search_memory_sync

router = APIRouter(prefix="/tasks", tags=["tasks"])


class CreateTaskRequest(BaseModel):
    user_input: str = Field(..., min_length=1, description="User requirement")
    provider_profile_id: str | None = None


class CreateTaskResponse(BaseModel):
    task_id: str
    status: str
    message: str
    task_submit_latency_ms: float | None = None


class FeedbackRequest(BaseModel):
    feedback: str = Field("", description="Human feedback")
    approved: bool | None = Field(None, description="Approval decision")


class TaskStatusResponse(BaseModel):
    task_id: str
    status: str
    current_node: str
    reflow_count: int
    interrupt_info: dict | list | str | None = None
    clarified_requirement: dict | None = None
    user_input: str = ""
    review_result: dict | None = None
    prd_doc: dict | None = None
    technical_design: dict | None = None
    user_manual: dict | None = None
    metrics: dict | None = None
    provider_profile_id: str | None = None
    error_message: str | None = None
    steer_history: list[dict] | None = None


class ChatRequest(BaseModel):
    content: str = Field(..., min_length=1)


class SteerRequest(BaseModel):
    content: str = Field(..., min_length=1)
    target_node: str = Field("engineer", pattern="^(planner|solution|engineer)$")


@router.get("")
async def list_tasks_endpoint(limit: int = 50, offset: int = 0):
    return await repo_task.list_tasks(limit=limit, offset=offset)


@router.post("", response_model=CreateTaskResponse)
async def create_task(req: CreateTaskRequest):
    """Create a task quickly and run the graph in the background."""
    started = time.perf_counter()
    if req.provider_profile_id and not await repo_provider.get_profile(req.provider_profile_id):
        raise HTTPException(status_code=404, detail="Provider profile not found")
    task_id = await repo_task.create_task(req.user_input, req.provider_profile_id)
    initial_state = {
        "user_input": req.user_input,
        "task_id": task_id,
        "max_reflow_count": get_settings().max_reflow_count,
        "provider_profile_id": req.provider_profile_id,
        "metadata": {
            "task_id": task_id,
            "metrics": {
                "api_timeout": False,
                "background_task_success": None,
            },
        },
    }
    initial_state = merge_task_metric(
        initial_state,
        api_timeout=False,
    )
    await repo_task.update_task(
        task_id,
        status="queued",
        current_node="queued",
        state_snapshot=initial_state,
    )
    await enqueue_start(task_id, initial_state)
    submit_latency_ms = round((time.perf_counter() - started) * 1000, 3)
    initial_state = merge_task_metric(
        initial_state,
        task_submit_latency_ms=submit_latency_ms,
    )
    await repo_task.update_task(task_id, state_snapshot=initial_state)
    logger.info("Task queued", extra={"task_id": task_id, "latency_ms": submit_latency_ms})
    return CreateTaskResponse(
        task_id=task_id,
        status="queued",
        message="Task created and queued for background execution.",
        task_submit_latency_ms=submit_latency_ms,
    )


@router.get("/stats")
async def get_task_stats():
    """仪表盘任务汇总：一次 GROUP BY 统计，不受列表分页条数限制。

    分桶口径：
      - running   = 排队中 / 执行中 / 正在安全暂停（流程仍在推进）
      - pending   = 待人工处理（评审/澄清中断）+ 已暂停（等用户恢复）
      - failed    = error（未达标，需优先排查的失败任务）
      - cancelled 仅计入 total，不单列。
    """
    by_status = await repo_task.count_tasks_by_status()

    def pick(*names: str) -> int:
        return sum(by_status.get(name, 0) for name in names)

    return {
        "total": sum(by_status.values()),
        "completed": pick("completed"),
        "running": pick("queued", "running", "pausing"),
        "pending": pick("waiting_human", "paused"),
        "failed": pick("error"),
        "cancelled": pick("cancelled"),
        "by_status": by_status,
    }


@router.get("/{task_id}", response_model=TaskStatusResponse)
async def get_task_status(task_id: str):
    task = await repo_task.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")

    state_snapshot = task.get("state_snapshot") or {}
    interrupt_info = state_snapshot.get("interrupt_info")
    checkpoint_seen = False
    try:
        graph_state = get_graph().get_state(make_config(task_id))
        checkpoint_seen = _has_materialized_graph_state(graph_state) or has_checkpoint(task_id)
        values = graph_state.values if hasattr(graph_state, "values") else {}
        if isinstance(values, dict) and values.get("__interrupt__"):
            interrupt_info = values["__interrupt__"]
    except Exception as exc:
        logger.warning(f"Could not read graph checkpoint for task {task_id}: {exc}")

    if task["status"] in {"waiting_human", "running", "queued"}:
        existing_metrics = extract_metrics(state_snapshot)
        expected_coverage = 1.0 if state_snapshot else 0.0
        metrics_changed = (
            existing_metrics.get("checkpoint_recovered") != checkpoint_seen
            or existing_metrics.get("state_persistence_coverage") != expected_coverage
        )
        state_snapshot = merge_task_metric(
            state_snapshot,
            checkpoint_recovered=checkpoint_seen,
            state_persistence_coverage=expected_coverage,
        )
        if metrics_changed and task["status"] != "running":
            await repo_task.update_task(task_id, state_snapshot=state_snapshot)

    effective_node = task["current_node"]
    effective_reflow_count = task["reflow_count"]
    if task["status"] in {"running", "pausing", "resuming"}:
        live_progress = get_task_progress(task_id)
        if live_progress:
            if live_progress.get("current_node"):
                effective_node = live_progress["current_node"]
            live_reflow = live_progress.get("reflow_count")
            if isinstance(live_reflow, int) and not isinstance(live_reflow, bool):
                effective_reflow_count = max(effective_reflow_count, live_reflow)
    if task["status"] == "waiting_human" and _is_clarification_interrupt(interrupt_info):
        effective_node = "human_clarification"
    return TaskStatusResponse(
        task_id=task["task_id"],
        status=task["status"],
        current_node=effective_node,
        reflow_count=effective_reflow_count,
        interrupt_info=interrupt_info,
        clarified_requirement=state_snapshot.get("clarified_requirement"),
        user_input=task.get("user_input", ""),
        review_result=state_snapshot.get("review_result"),
        prd_doc=state_snapshot.get("prd_doc"),
        technical_design=state_snapshot.get("technical_design"),
        user_manual=state_snapshot.get("user_manual"),
        metrics=extract_metrics(state_snapshot),
        provider_profile_id=task.get("provider_profile_id"),
        error_message=state_snapshot.get("error_message"),
        steer_history=state_snapshot.get("steer_history") or [],
    )


@router.delete("/{task_id}")
async def delete_task_endpoint(task_id: str):
    task = await repo_task.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task["status"] in {"queued", "running", "pausing", "resuming"}:
        raise HTTPException(status_code=409, detail="Stop the running task before deleting it")
    deleted = await repo_task.delete_task(task_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Task not found")
    checkpoint_deleted = True
    try:
        get_checkpointer().delete_thread(task_id)
    except Exception as exc:
        checkpoint_deleted = False
        logger.warning(f"Could not delete checkpoint for task {task_id}: {exc}")
    outputs_deleted = True
    try:
        _delete_task_output(task_id)
    except (OSError, ValueError) as exc:
        outputs_deleted = False
        logger.warning(f"Could not delete output files for task {task_id}: {exc}")
    memories_deleted = delete_task_memories_sync(task_id) >= 0
    return {
        "task_id": task_id,
        "deleted": True,
        "checkpoint_deleted": checkpoint_deleted,
        "outputs_deleted": outputs_deleted,
        "memories_deleted": memories_deleted,
    }


def _delete_task_output(task_id: str) -> None:
    """Remove this task's generated files without following an output symlink."""
    if not task_id or task_id in {".", ".."} or "/" in task_id or "\\" in task_id:
        raise ValueError("Invalid task id for output cleanup")
    output_dir = get_settings().output_dir
    output_root = output_dir.resolve()
    task_output = output_dir / task_id
    if task_output.is_symlink():
        task_output.unlink()
        return
    resolved_output = task_output.resolve()
    if resolved_output == output_root or output_root not in resolved_output.parents:
        raise ValueError("Task output path is outside the configured output directory")
    if resolved_output.is_dir():
        shutil.rmtree(resolved_output)
    elif resolved_output.exists():
        resolved_output.unlink()


def _has_materialized_graph_state(graph_state: Any) -> bool:
    if graph_state is None:
        return False
    values = getattr(graph_state, "values", None)
    tasks = getattr(graph_state, "tasks", None)
    next_nodes = getattr(graph_state, "next", None)
    created_at = getattr(graph_state, "created_at", None)
    return bool(created_at or values or tasks or next_nodes)


def _is_clarification_interrupt(value: Any) -> bool:
    """Recognize clarification interrupts after LangGraph serialization."""
    if isinstance(value, dict):
        if value.get("type") == "clarification":
            return True
        return any(_is_clarification_interrupt(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_is_clarification_interrupt(item) for item in value)
    text = str(value)
    return "'type': 'clarification'" in text or '"type": "clarification"' in text


@router.post("/{task_id}/feedback")
async def submit_feedback(task_id: str, req: FeedbackRequest):
    task = await repo_task.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task["status"] != "waiting_human":
        raise HTTPException(status_code=400, detail="Task is not waiting for human feedback")
    if task["current_node"] == "reviewer" and req.approved is None:
        raise HTTPException(status_code=400, detail="Reviewer stage requires an approval decision")
    if task["current_node"] != "reviewer" and req.approved is not None:
        raise HTTPException(status_code=400, detail="Approval is only available at the reviewer stage")
    # Keep the reviewer quality gate authoritative. A human can reject and
    # trigger rework, but cannot approve a delivery that failed validation.
    if task["current_node"] == "reviewer" and req.approved is True:
        review_result = (task.get("state_snapshot") or {}).get("review_result")
        if not isinstance(review_result, dict) or review_result.get("passed") is not True:
            raise HTTPException(
                status_code=409,
                detail="Reviewer result is missing or failed; approval is unavailable until validation passes",
            )
    if not has_checkpoint(task_id):
        raise HTTPException(status_code=409, detail="Graph checkpoint is missing for this task")

    await repo_task.save_feedback(
        task_id,
        content=req.feedback,
        node=task["current_node"],
        feedback_type="approval" if req.approved is not None else "clarification",
    )
    resume_data: Any = (
        {"approved": req.approved, "feedback": req.feedback}
        if req.approved is not None
        else req.feedback
    )
    state_snapshot = merge_task_metric(
        task.get("state_snapshot") or {},
        resume_requested=True,
        resume_success=None,
    )
    await repo_task.update_task(
        task_id,
        status="queued",
        current_node="queued",
        state_snapshot=state_snapshot,
    )
    await enqueue_resume(task_id, resume_data)
    return {
        "task_id": task_id,
        "status": "queued",
        "current_node": "queued",
        "message": "Feedback accepted and queued for background resume.",
    }


@router.get("/{task_id}/messages")
async def list_task_messages(task_id: str):
    if await repo_task.get_task(task_id) is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return await repo_chat.list_messages(task_id)


@router.post("/{task_id}/chat")
async def task_chat(task_id: str, req: ChatRequest):
    task = await repo_task.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    await repo_chat.add_message(task_id, "user", req.content, "chat", ["prd_doc", "technical_design", "review_result"])
    history = await repo_chat.list_messages(task_id, limit=20)
    rag_hits = search_memory_sync(req.content, top_k=3, memory_types=["case", "review", "chat"])
    memory_context = [{
        "content": item.get("content", "")[:900],
        "source": item.get("source", "memory"),
        "score": item.get("score", 0),
        "memory_type": (item.get("metadata") or {}).get("memory_type", "memory"),
        "task_id": (item.get("metadata") or {}).get("task_id"),
    } for item in rag_hits]
    context = {
        "user_input": task.get("user_input", ""),
        "prd_doc": (task.get("state_snapshot") or {}).get("prd_doc"),
        "technical_design": (task.get("state_snapshot") or {}).get("technical_design"),
        "review_result": (task.get("state_snapshot") or {}).get("review_result"),
        "memory": memory_context,
    }
    profile = await repo_provider.get_profile(task.get("provider_profile_id")) if task.get("provider_profile_id") else None
    llm = get_llm_for_profile(profile) if profile else get_llm()
    messages = [SystemMessage(content="你是当前需求交付任务的 Chat 助手。只基于任务上下文回答，不要擅自修改任务。任务上下文：" + str(context))]
    messages += [HumanMessage(content=item["content"]) for item in history[-10:]]
    try:
        response = await __import__("asyncio").to_thread(llm.invoke, messages)
        answer = str(response.content)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Chat provider failed: {str(exc)[:240]}") from exc
    citation_refs = [f"memory:{(item.get('metadata') or {}).get('task_id') or item.get('source', 'memory')}" for item in rag_hits]
    saved = await repo_chat.add_message(task_id, "assistant", answer, "chat", ["prd_doc", "technical_design", "review_result"] + citation_refs)
    return saved


@router.post("/{task_id}/steer")
async def steer_task(task_id: str, req: SteerRequest):
    task = await repo_task.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    existing = await repo_chat.find_duplicate_steer(task_id, req.content, req.target_node)
    if existing and existing["status"] == "applied":
        return {**existing, "message": "This steer instruction is already applied."}
    if task["status"] in {"completed", "error", "cancelled"}:
        raise HTTPException(status_code=400, detail="Task is not steerable in its current state")
    if existing:
        message = "This steer instruction is already applied." if existing["status"] == "applied" else "This steer instruction is already queued."
        return {**existing, "message": message}
    instruction = await repo_chat.add_steer(task_id, req.content, req.target_node)
    await repo_chat.add_message(task_id, "user", req.content, "steer", ["steer_queue"])
    if task["status"] == "waiting_human":
        await repo_task.update_task(task_id, status="queued", current_node="queued", control_requested="")
        await enqueue_resume(task_id, req.content)
    elif task["status"] == "paused":
        # A paused task has reached a safe checkpoint. Resume it so the worker
        # can apply the queued instruction and re-enter the requested node.
        await repo_task.update_task(task_id, status="queued", current_node="queued", control_requested="")
        if has_checkpoint(task_id):
            await enqueue_resume(task_id, {})
        else:
            # It may have been paused while still queued, before its first node.
            snapshot = task.get("state_snapshot") or {
                "user_input": task.get("user_input", ""),
                "task_id": task_id,
                "max_reflow_count": get_settings().max_reflow_count,
                "provider_profile_id": task.get("provider_profile_id"),
            }
            await enqueue_start(task_id, snapshot)
    elif task["status"] == "pausing":
        # The user's insert action supersedes the pending pause and lets the
        # active worker apply this instruction at its next safe checkpoint.
        await repo_task.update_task(task_id, control_requested="steer")
    else:
        await repo_task.update_task(task_id, control_requested="steer")
    return {**instruction, "message": "Steer instruction queued for the next safe checkpoint."}


async def _control(task_id: str, requested: str, allowed: set[str]):
    task = await repo_task.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task["status"] not in allowed:
        raise HTTPException(status_code=400, detail=f"Task cannot be {requested} from {task['status']}")
    if requested == "pause":
        # A running graph call cannot be interrupted safely. Keep it visibly
        # pausing until _run_job saves the returned checkpoint.
        status = "paused" if task["status"] == "queued" else "pausing"
    else:
        status = "cancelled" if requested == "cancel" else "queued"
    await repo_task.update_task(task_id, status=status, control_requested=requested)
    if requested == "resume":
        if has_checkpoint(task_id):
            await enqueue_resume(task_id, {})
        else:
            # A task paused before its first graph checkpoint has no interrupt
            # to resume. Start it from the persisted initial state instead.
            snapshot = task.get("state_snapshot") or {
                "user_input": task.get("user_input", ""),
                "task_id": task_id,
                "max_reflow_count": get_settings().max_reflow_count,
                "provider_profile_id": task.get("provider_profile_id"),
            }
            await enqueue_start(task_id, snapshot)
    return {"task_id": task_id, "status": status}


@router.post("/{task_id}/pause")
async def pause_task(task_id: str):
    return await _control(task_id, "pause", {"queued", "running"})


@router.post("/{task_id}/resume")
async def resume_task(task_id: str):
    task = await repo_task.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task and task["status"] == "waiting_human":
        raise HTTPException(status_code=409, detail="Task is waiting for human feedback; submit clarification or use Insert into current task")
    if task["status"] in {"queued", "running", "resuming"}:
        return {"task_id": task_id, "status": task["status"], "message": "Task is already active."}
    if task["status"] == "pausing":
        raise HTTPException(status_code=409, detail="Task is reaching a safe pause point; retry resume after it is paused")
    return await _control(task_id, "resume", {"paused"})


@router.post("/{task_id}/cancel")
async def cancel_task(task_id: str):
    return await _control(task_id, "cancel", {"queued", "running", "pausing", "paused", "waiting_human"})


@router.get("/{task_id}/result")
async def get_task_result(task_id: str):
    task = await repo_task.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")

    result_data = task.get("result", {})
    if not result_data or task["status"] != "completed":
        raise HTTPException(status_code=400, detail="Task is not completed")

    try:
        exported = export_deliverable(result_data, task_id)
    except Exception as exc:
        logger.error(f"Export failed: {exc}", extra={"task_id": task_id})
        exported = {}

    return {
        "task_id": task_id,
        "deliverable": result_data,
        "exported_files": exported,
    }


@router.post("/{task_id}/manual")
async def generate_user_manual(task_id: str):
    """Generate/re-generate the requested text manual from an existing delivery."""
    task = await repo_task.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task["status"] != "completed":
        raise HTTPException(status_code=400, detail="Task must be completed before generating a manual")
    state = dict(task.get("result") or task.get("state_snapshot") or {})
    if not state.get("prd_doc"):
        raise HTTPException(status_code=409, detail="Completed task has no PRD to document")
    state["user_manual"] = build_user_manual(state)
    exported = export_deliverable(state, task_id)
    await repo_task.update_task(task_id, result=state, state_snapshot=state)
    return {"task_id": task_id, "deliverable": state, "user_manual": state["user_manual"], "exported_files": exported}
