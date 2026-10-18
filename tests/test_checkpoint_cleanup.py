from collections import defaultdict

from app.graph.checkpoints import PersistentMemorySaver


def test_deleting_thread_removes_persisted_checkpoints_and_writes(tmp_path):
    path = tmp_path / "checkpoints.sqlite"
    saver = PersistentMemorySaver(path)
    saver.storage["task-remove"][""]["checkpoint-1"] = {"id": "checkpoint-1"}
    saver.storage["task-keep"][""]["checkpoint-2"] = {"id": "checkpoint-2"}
    saver.writes = defaultdict(dict, {
        ("task-remove", "", "checkpoint-1"): {"write-1": ("task-remove", None)},
        ("task-keep", "", "checkpoint-2"): {"write-2": ("task-keep", None)},
    })
    saver.blobs = {
        ("task-remove", "", "channel", "value-1"): ("bytes", b"remove"),
        ("task-keep", "", "channel", "value-2"): ("bytes", b"keep"),
    }
    saver._persist()

    saver.delete_thread("task-remove")
    restored = PersistentMemorySaver(path)

    assert not restored.has_thread("task-remove")
    assert restored.has_thread("task-keep")
    assert all(key[0] != "task-remove" for key in restored.writes)
    assert all(key[0] != "task-remove" for key in restored.blobs)
