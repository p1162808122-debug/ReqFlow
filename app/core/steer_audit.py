"""Deterministic evidence of artifact changes after a Steer instruction."""

from __future__ import annotations

import hashlib
import json
from typing import Any


ARTIFACTS = ("clarified_requirement", "prd_doc", "technical_design", "user_manual")


def artifact_hashes(state: dict[str, Any]) -> dict[str, str]:
    hashes = {}
    for name in ARTIFACTS:
        value = state.get(name)
        if not value:
            continue
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
        hashes[name] = hashlib.sha256(encoded).hexdigest()
    return hashes


def summarize_steer_changes(history: list[dict], state: dict[str, Any]) -> list[dict]:
    """Mark exactly which stored deliverables differ from the pre-Steer snapshot."""
    after = artifact_hashes(state)
    summarized = []
    for item in history:
        baseline = item.get("before_artifact_hashes") or {}
        changed = [name for name in ARTIFACTS if after.get(name) and after.get(name) != baseline.get(name)]
        summarized.append({
            **item,
            "changed_areas": changed,
            "artifact_changed": bool(changed),
        })
    return summarized


def merge_steer_history(history: list[dict], previous: list[dict]) -> list[dict]:
    """Keep durable application status when graph checkpoints return stale history."""
    previous_by_id = {
        item.get("instruction_id"): item
        for item in previous
        if isinstance(item, dict) and item.get("instruction_id")
    }
    merged: list[dict] = []
    seen: set[str] = set()
    for item in history:
        if not isinstance(item, dict):
            continue
        instruction_id = item.get("instruction_id")
        prior = previous_by_id.get(instruction_id) if instruction_id else None
        combined = {**(prior or {}), **item}
        if prior and prior.get("status") == "applied":
            combined["status"] = "applied"
            combined["applied_at"] = prior.get("applied_at") or item.get("applied_at")
        merged.append(combined)
        if instruction_id:
            seen.add(str(instruction_id))
    for item in previous:
        if not isinstance(item, dict):
            continue
        instruction_id = item.get("instruction_id")
        if instruction_id and str(instruction_id) not in seen:
            merged.append(item)
    return merged[-50:]
