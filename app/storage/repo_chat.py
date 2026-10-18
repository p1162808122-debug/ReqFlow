"""Persistent task chat and steer instruction records."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from sqlalchemy import select
from app.storage.db import ChatMessageRecord, SteerInstructionRecord, get_db_session


def _message(row: ChatMessageRecord) -> dict:
    return {"message_id": row.message_id, "task_id": row.task_id, "role": row.role, "content": row.content, "source": row.source, "context_refs": json.loads(row.context_refs or "[]"), "created_at": str(row.created_at)}


def _instruction(row: SteerInstructionRecord) -> dict:
    return {"instruction_id": row.instruction_id, "task_id": row.task_id, "content": row.content, "target_node": row.target_node, "status": row.status, "created_at": str(row.created_at), "applied_at": str(row.applied_at) if row.applied_at else None}


async def add_message(task_id: str, role: str, content: str, source: str = "chat", context_refs: list[str] | None = None) -> dict:
    async with get_db_session() as session:
        row = ChatMessageRecord(message_id=str(uuid.uuid4()), task_id=task_id, role=role, content=content, source=source, context_refs=json.dumps(context_refs or []))
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return _message(row)


async def list_messages(task_id: str, limit: int = 100) -> list[dict]:
    async with get_db_session() as session:
        result = await session.execute(select(ChatMessageRecord).where(ChatMessageRecord.task_id == task_id).order_by(ChatMessageRecord.id.asc()).limit(limit))
        return [_message(row) for row in result.scalars().all()]


async def add_steer(task_id: str, content: str, target_node: str) -> dict:
    async with get_db_session() as session:
        row = SteerInstructionRecord(instruction_id=str(uuid.uuid4()), task_id=task_id, content=content, target_node=target_node)
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return _instruction(row)


async def pending_steers(task_id: str) -> list[dict]:
    async with get_db_session() as session:
        result = await session.execute(select(SteerInstructionRecord).where(SteerInstructionRecord.task_id == task_id, SteerInstructionRecord.status == "pending").order_by(SteerInstructionRecord.id.asc()))
        return [_instruction(row) for row in result.scalars().all()]


async def find_duplicate_steer(task_id: str, content: str, target_node: str) -> dict | None:
    """Return an identical pending or applied instruction for retry idempotency."""
    async with get_db_session() as session:
        result = await session.execute(select(SteerInstructionRecord).where(
            SteerInstructionRecord.task_id == task_id,
            SteerInstructionRecord.status.in_(["pending", "applied"]),
            SteerInstructionRecord.content == content,
            SteerInstructionRecord.target_node == target_node,
        ).order_by(SteerInstructionRecord.id.desc()))
        row = result.scalars().first()
        return _instruction(row) if row else None


async def mark_steers_applied(task_id: str) -> list[dict]:
    async with get_db_session() as session:
        result = await session.execute(select(SteerInstructionRecord).where(SteerInstructionRecord.task_id == task_id, SteerInstructionRecord.status == "pending").order_by(SteerInstructionRecord.id.asc()))
        rows = result.scalars().all()
        now = datetime.now(timezone.utc)
        for row in rows:
            row.status = "applied"
            row.applied_at = now
        await session.commit()
        return [_instruction(row) for row in rows]
