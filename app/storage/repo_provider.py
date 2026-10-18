"""Provider profile persistence for local single-user deployments."""
from __future__ import annotations

import json
import uuid
from datetime import datetime

from sqlalchemy import delete, select, update

from app.storage.db import ProviderProfile, get_db_session


def _public(row: ProviderProfile) -> dict:
    return {
        "profile_id": row.profile_id,
        "provider": row.provider,
        "base_url": row.base_url,
        "model": row.model,
        "capabilities": json.loads(row.capabilities or "{}"),
        "created_at": str(row.created_at),
        "last_tested_at": str(row.last_tested_at) if row.last_tested_at else None,
    }


async def create_profile(provider: str, base_url: str, model: str, api_key: str, capabilities: dict | None = None) -> dict:
    profile_id = str(uuid.uuid4())[:12]
    async with get_db_session() as session:
        row = ProviderProfile(profile_id=profile_id, provider=provider, base_url=base_url.rstrip("/"), model=model, api_key=api_key, capabilities=json.dumps(capabilities or {}))
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return _public(row)


async def get_profile(profile_id: str) -> dict | None:
    async with get_db_session() as session:
        result = await session.execute(select(ProviderProfile).where(ProviderProfile.profile_id == profile_id))
        row = result.scalar_one_or_none()
        if row is None:
            return None
        return {**_public(row), "api_key": row.api_key}


async def list_profiles() -> list[dict]:
    async with get_db_session() as session:
        result = await session.execute(select(ProviderProfile).order_by(ProviderProfile.created_at.desc()))
        return [_public(row) for row in result.scalars().all()]


async def mark_tested(profile_id: str, capabilities: dict) -> None:
    async with get_db_session() as session:
        await session.execute(update(ProviderProfile).where(ProviderProfile.profile_id == profile_id).values(capabilities=json.dumps(capabilities), last_tested_at=datetime.utcnow()))
        await session.commit()


async def delete_profile(profile_id: str) -> bool:
    async with get_db_session() as session:
        result = await session.execute(
            delete(ProviderProfile).where(ProviderProfile.profile_id == profile_id)
        )
        await session.commit()
        return bool(result.rowcount)
