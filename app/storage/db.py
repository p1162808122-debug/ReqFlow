"""数据库连接与会话管理。

使用 SQLAlchemy 2.0 异步引擎 + aiosqlite。
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy import Column, DateTime, Integer, String, Text, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    """SQLAlchemy 声明基类。"""
    pass


class TaskRecord(Base):
    """任务记录表。"""

    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(String(64), unique=True, nullable=False, index=True)
    user_input = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="created")
    current_node = Column(String(64), default="")
    state_snapshot = Column(Text, default="{}")
    result = Column(Text, default="{}")
    reflow_count = Column(Integer, default=0)
    provider_profile_id = Column(String(64), nullable=True, index=True)
    control_requested = Column(String(32), nullable=True, default="")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class FeedbackRecord(Base):
    """人工反馈记录表。"""

    __tablename__ = "feedbacks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(String(64), nullable=False, index=True)
    node = Column(String(64), default="")
    feedback_type = Column(String(32), default="general")
    content = Column(Text, default="")
    created_at = Column(DateTime, server_default=func.now())


class ProviderProfile(Base):
    """User-provided model connection profile. API keys are stored only for local use."""

    __tablename__ = "provider_profiles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    profile_id = Column(String(64), unique=True, nullable=False, index=True)
    provider = Column(String(32), nullable=False, default="openai_compatible")
    base_url = Column(String(500), nullable=False)
    model = Column(String(200), nullable=False)
    api_key = Column(Text, nullable=False, default="")
    capabilities = Column(Text, default="{}")
    created_at = Column(DateTime, server_default=func.now())
    last_tested_at = Column(DateTime, nullable=True)


class ChatMessageRecord(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    message_id = Column(String(64), unique=True, nullable=False, index=True)
    task_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False)
    content = Column(Text, nullable=False, default="")
    source = Column(String(16), nullable=False, default="chat")
    context_refs = Column(Text, default="[]")
    created_at = Column(DateTime, server_default=func.now())


class SteerInstructionRecord(Base):
    __tablename__ = "steer_instructions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    instruction_id = Column(String(64), unique=True, nullable=False, index=True)
    task_id = Column(String(64), nullable=False, index=True)
    content = Column(Text, nullable=False)
    target_node = Column(String(32), nullable=False, default="engineer")
    status = Column(String(16), nullable=False, default="pending")
    created_at = Column(DateTime, server_default=func.now())
    applied_at = Column(DateTime, nullable=True)


_engine = None
_session_factory = None


async def get_engine():
    """获取异步数据库引擎（单例）。"""
    global _engine
    if _engine is None:
        settings = get_settings()
        # 确保 data 目录存在
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        _engine = create_async_engine(settings.database_url, echo=False)
    return _engine


async def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """获取异步 Session 工厂。"""
    global _session_factory
    if _session_factory is None:
        engine = await get_engine()
        _session_factory = async_sessionmaker(engine, expire_on_commit=False)
    return _session_factory


async def init_db():
    """初始化数据库（创建表）。"""
    engine = await get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@asynccontextmanager
async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """获取一个数据库会话（异步上下文管理器，自动 close）。"""
    factory = await get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        await session.close()
