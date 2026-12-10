"""任务存储仓库 —— 封装任务 CRUD 操作。"""

from __future__ import annotations

import json
import uuid

from sqlalchemy import delete, func, select, update

from app.storage.db import (
    TaskRecord,
    FeedbackRecord,
    ChatMessageRecord,
    SteerInstructionRecord,
    get_db_session,
)


async def create_task(user_input: str, provider_profile_id: str | None = None) -> str:
    """创建新任务，返回 task_id。"""
    task_id = str(uuid.uuid4())[:8]
    async with get_db_session() as session:
        record = TaskRecord(
            task_id=task_id,
            user_input=user_input,
            status="created",
            provider_profile_id=provider_profile_id,
        )
        session.add(record)
        await session.commit()
    return task_id


async def get_task(task_id: str) -> dict | None:
    """根据 task_id 查询任务。"""
    async with get_db_session() as session:
        stmt = select(TaskRecord).where(TaskRecord.task_id == task_id)
        result = await session.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            return None
        return {
            "task_id": record.task_id,
            "user_input": record.user_input,
            "status": record.status,
            "current_node": record.current_node,
            "state_snapshot": json.loads(record.state_snapshot or "{}"),
            "result": json.loads(record.result or "{}"),
            "reflow_count": record.reflow_count,
            "provider_profile_id": record.provider_profile_id,
            "created_at": str(record.created_at),
            "updated_at": str(record.updated_at),
        }


async def update_task(task_id: str, **kwargs) -> None:
    """更新任务字段。"""
    async with get_db_session() as session:
        # 特殊处理 dict -> json 字段
        for key in ("state_snapshot", "result"):
            if key in kwargs and isinstance(kwargs[key], dict):
                kwargs[key] = json.dumps(kwargs[key], ensure_ascii=False)
        stmt = update(TaskRecord).where(TaskRecord.task_id == task_id).values(**kwargs)
        await session.execute(stmt)
        await session.commit()


async def delete_task(task_id: str) -> bool:
    """Delete a task and its task-scoped records. Returns whether it existed."""
    async with get_db_session() as session:
        result = await session.execute(select(TaskRecord).where(TaskRecord.task_id == task_id))
        task = result.scalar_one_or_none()
        if task is None:
            return False
        await session.execute(delete(FeedbackRecord).where(FeedbackRecord.task_id == task_id))
        await session.execute(delete(ChatMessageRecord).where(ChatMessageRecord.task_id == task_id))
        await session.execute(delete(SteerInstructionRecord).where(SteerInstructionRecord.task_id == task_id))
        await session.delete(task)
        await session.commit()
    return True


async def save_feedback(task_id: str, content: str, node: str = "", feedback_type: str = "general") -> None:
    """保存人工反馈记录。"""
    async with get_db_session() as session:
        record = FeedbackRecord(
            task_id=task_id,
            node=node,
            feedback_type=feedback_type,
            content=content,
        )
        session.add(record)
        await session.commit()


async def list_tasks(limit: int = 50, offset: int = 0) -> list[dict]:
    """列出任务（分页）。"""
    async with get_db_session() as session:
        stmt = (
            select(TaskRecord)
            .order_by(TaskRecord.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await session.execute(stmt)
        records = result.scalars().all()
        return [
            {
                "task_id": r.task_id,
                "user_input": r.user_input[:100],
                "status": r.status,
                "current_node": r.current_node,
                "created_at": str(r.created_at),
            }
            for r in records
        ]


async def count_tasks_by_status() -> dict[str, int]:
    """按状态统计任务数量，供仪表盘汇总使用。

    用一条 GROUP BY 查询得到全量计数，避免前端靠截取最近 N 条列表来估算总数。
    """
    async with get_db_session() as session:
        stmt = select(TaskRecord.status, func.count()).group_by(TaskRecord.status)
        result = await session.execute(stmt)
        return {str(status): int(count) for status, count in result.all()}


async def list_tasks_by_status(statuses: list[str], limit: int = 200) -> list[dict]:
    """List tasks whose status is in the provided set."""
    if not statuses:
        return []
    async with get_db_session() as session:
        stmt = (
            select(TaskRecord)
            .where(TaskRecord.status.in_(statuses))
            .order_by(TaskRecord.updated_at.asc())
            .limit(limit)
        )
        result = await session.execute(stmt)
        records = result.scalars().all()
        return [
            {
                "task_id": r.task_id,
                "user_input": r.user_input,
                "status": r.status,
                "current_node": r.current_node,
                "state_snapshot": json.loads(r.state_snapshot or "{}"),
                "result": json.loads(r.result or "{}"),
                "reflow_count": r.reflow_count,
                "created_at": str(r.created_at),
                "updated_at": str(r.updated_at),
            }
            for r in records
        ]
