"""Lightweight task and node observability helpers."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from langgraph.errors import GraphBubbleUp

from app.core.logger import logger

_active_progress_lock = threading.Lock()
_active_task_progress: dict[str, dict[str, Any]] = {}


def begin_task_progress(task_id: str, *, current_node: str = "", reflow_count: int = 0) -> None:
    """Register an active background task so node wrappers can report live progress."""
    if not task_id:
        return
    with _active_progress_lock:
        _active_task_progress[task_id] = {
            "current_node": current_node,
            "reflow_count": int(reflow_count or 0),
        }


def update_task_progress(
    task_id: str,
    *,
    current_node: str,
    reflow_count: int | None = None,
) -> None:
    """Update live node progress for a registered active task."""
    if not task_id or not current_node:
        return
    with _active_progress_lock:
        entry = _active_task_progress.get(task_id)
        if entry is None:
            return
        entry["current_node"] = current_node
        if reflow_count is not None:
            entry["reflow_count"] = int(reflow_count)


def get_task_progress(task_id: str) -> dict[str, Any] | None:
    """Return a copy of the live progress for an active task, or None if inactive."""
    if not task_id:
        return None
    with _active_progress_lock:
        entry = _active_task_progress.get(task_id)
        return dict(entry) if entry is not None else None


def clear_task_progress(task_id: str) -> None:
    """Remove live progress state after a background job finishes persisting its state."""
    if not task_id:
        return
    with _active_progress_lock:
        _active_task_progress.pop(task_id, None)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def trace_node(node_name: str, llm_calls: int = 1):
    """Wrap a LangGraph node and append runtime metrics to its output."""

    def decorator(func: Callable[[dict], dict]):
        def wrapper(state: dict) -> dict:
            started = time.perf_counter()
            task_id = state.get("task_id", "") if isinstance(state, dict) else ""
            if task_id:
                raw_reflow = state.get("reflow_count")
                reflow_count = raw_reflow if isinstance(raw_reflow, int) else None
                update_task_progress(task_id, current_node=node_name, reflow_count=reflow_count)
            try:
                result = func(state)
            except GraphBubbleUp:
                # LangGraph uses bubble-up exceptions for interrupts and other
                # control flow. They are expected workflow transitions, not node failures.
                raise
            except Exception:
                duration = time.perf_counter() - started
                _record_error(state, node_name, duration)
                raise

            duration = time.perf_counter() - started
            if not isinstance(result, dict):
                return result

            if task_id:
                result_reflow = result.get("reflow_count")
                if isinstance(result_reflow, int):
                    update_task_progress(task_id, current_node=node_name, reflow_count=result_reflow)

            metadata = dict(state.get("metadata") or {})
            metadata.update(result.get("metadata") or {})
            metrics = dict(metadata.get("metrics") or {})
            node_latencies = list(metrics.get("node_latencies") or [])
            node_latencies.append({"node": node_name, "duration_seconds": round(duration, 4)})
            metrics["node_latencies"] = node_latencies
            metrics["node_latency_seconds"] = round(
                sum(item["duration_seconds"] for item in node_latencies) / len(node_latencies),
                4,
            )
            metrics["llm_call_count"] = int(metrics.get("llm_call_count") or 0) + llm_calls
            metrics.setdefault("node_error_count", 0)
            metadata["metrics"] = metrics

            logs = list(result.get("execution_logs") or [])
            logs.append(
                {
                    "node": node_name,
                    "timestamp": utc_now_iso(),
                    "duration_seconds": round(duration, 4),
                    "event": "node_completed",
                }
            )
            result["metadata"] = metadata
            result["execution_logs"] = logs
            return result

        return wrapper

    return decorator


def merge_task_metric(state_snapshot: dict[str, Any] | None, **metrics: Any) -> dict[str, Any]:
    state = dict(state_snapshot or {})
    metadata = dict(state.get("metadata") or {})
    current = dict(metadata.get("metrics") or {})
    current.update({key: value for key, value in metrics.items() if value is not None})
    metadata["metrics"] = current
    state["metadata"] = metadata
    return state


def extract_metrics(state_snapshot: dict[str, Any] | None) -> dict[str, Any]:
    return dict(((state_snapshot or {}).get("metadata") or {}).get("metrics") or {})


def _record_error(state: dict, node_name: str, duration: float) -> None:
    metadata = dict(state.get("metadata") or {})
    metrics = dict(metadata.get("metrics") or {})
    metrics["node_error_count"] = int(metrics.get("node_error_count") or 0) + 1
    metadata["metrics"] = metrics
    state["metadata"] = metadata
    logger.error(
        "Node execution failed",
        extra={
            "node": node_name,
            "duration_seconds": round(duration, 4),
            "task_id": state.get("task_id", ""),
        },
    )
