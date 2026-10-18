"""Repository memory API backed by local ChromaDB with graceful fallback."""

from __future__ import annotations

from typing import Any

from app.core.logger import logger
from app.storage.memory_chroma import get_memory_store
from app.core.config import get_settings


def search_memory_sync(
    query: str,
    top_k: int = 3,
    memory_types: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Search local memory and return content, metadata, score, and source."""
    try:
        results = get_memory_store().search(
            query=query,
            top_k=top_k,
            memory_types=memory_types,
        )
        settings = get_settings()
        filtered = []
        for item in results:
            metadata = item.get("metadata") or {}
            score = float(item.get("score") or 0)
            source = str(item.get("source") or metadata.get("source") or "")
            if metadata.get("obsolete") in (True, "true", 1, "1"):
                continue
            # Relevance is mandatory for every source, including curated
            # seeds; a low-score seed must not be presented as task context.
            if score < settings.memory_min_score:
                continue
            if source != "seed":
                if metadata.get("review_passed") not in (True, "true", 1, "1"):
                    continue
                if float(metadata.get("quality_score") or metadata.get("overall_score") or 0) < 7:
                    continue
            filtered.append(item)
        logger.info(f"Memory search completed: hits={len(filtered)} query={query[:80]}")
        return filtered[:top_k]
    except Exception as exc:  # pragma: no cover - safety net for runtime fallback
        logger.warning(f"Memory search failed, continuing without memory: {exc}")
        return []


async def search_memory(
    query: str,
    top_k: int = 3,
    memory_types: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Async wrapper for memory search."""
    return search_memory_sync(query=query, top_k=top_k, memory_types=memory_types)


def delete_task_memories_sync(task_id: str) -> int:
    """Remove RAG entries whose source task is being deleted."""
    try:
        return get_memory_store().delete_task_records(task_id)
    except Exception as exc:  # pragma: no cover - defensive storage fallback
        logger.warning(f"Memory cleanup failed for task {task_id}: {exc}")
        return -1


def save_memory_sync(
    content: str,
    metadata: dict[str, Any] | None = None,
    memory_id: str | None = None,
) -> None:
    """Save a memory item to ChromaDB when available."""
    if not content.strip():
        return
    try:
        get_memory_store().save(content=content, metadata=metadata, memory_id=memory_id)
        logger.info(f"Memory save completed: content={content[:80]}")
    except Exception as exc:  # pragma: no cover
        logger.warning(f"Memory save failed, continuing without persistence: {exc}")


async def save_memory(content: str, metadata: dict[str, Any] | None = None) -> None:
    """Async wrapper for memory save."""
    save_memory_sync(content=content, metadata=metadata)
