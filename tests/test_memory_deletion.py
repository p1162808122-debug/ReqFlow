from app.storage.memory_chroma import ChromaMemoryStore


class _Collection:
    def __init__(self):
        self.removed = []

    def get(self, *, where, include):
        assert where == {"task_id": "task-1"}
        assert include == ["metadatas"]
        return {"ids": ["case_task-1", "review_task-1"]}

    def delete(self, *, ids):
        self.removed.extend(ids)


def test_memory_delete_removes_only_records_owned_by_task():
    store = ChromaMemoryStore()
    collection = _Collection()
    store._collection = collection
    store._fallback_records = [
        {"id": "fallback-task", "metadata": {"task_id": "task-1"}},
        {"id": "fallback-other", "metadata": {"task_id": "task-2"}},
    ]

    removed = store.delete_task_records("task-1")

    assert removed == 2
    assert collection.removed == ["case_task-1", "review_task-1"]
    assert [record["id"] for record in store._fallback_records] == ["fallback-other"]
