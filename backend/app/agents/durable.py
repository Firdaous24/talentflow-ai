"""LangGraph checkpoints that outlive the process (phase 9).

`DurableSaver` is LangGraph's own in-memory checkpointer, plus an export and an
import of one thread. The recruiter's evidence review runs one graph execution per
request (start until the `human_review` interrupt, then resume until the report);
after each execution the thread's checkpoints, pending writes and channel blobs are
exported, sealed with the CV version's data key and stored in `workflow_runs`.
The next request, possibly in a restarted process, imports them into a fresh saver
and `Command(resume=...)` continues from the real interrupt. Nothing is pickled:
values stay in LangGraph's own typed serialization, wrapped in JSON.
"""

import base64
from collections import defaultdict
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

SNAPSHOT_VERSION = 1


def _typed(value: tuple[str, bytes]) -> list[str]:
    kind, data = value
    return [kind, base64.b64encode(data).decode("ascii")]


def _untyped(value: list[str]) -> tuple[str, bytes]:
    kind, data = value
    return kind, base64.b64decode(data)


class DurableSaver(InMemorySaver):
    def export_thread(self, thread_id: str) -> dict[str, Any]:
        storage = [
            [namespace, checkpoint_id, _typed(checkpoint), _typed(metadata), parent]
            for namespace, checkpoints in self.storage.get(thread_id, {}).items()
            for checkpoint_id, (checkpoint, metadata, parent) in checkpoints.items()
        ]
        writes = [
            [namespace, checkpoint_id, task_id, index, channel, _typed(value), task_path]
            for (thread, namespace, checkpoint_id), entries in self.writes.items() if thread == thread_id
            for (task_id, index), (_, channel, value, task_path) in entries.items()
        ]
        blobs = [[namespace, channel, version, _typed(value)] for (thread, namespace, channel, version), value in self.blobs.items() if thread == thread_id]
        return {"version": SNAPSHOT_VERSION, "thread_id": thread_id, "storage": storage, "writes": writes, "blobs": blobs}

    @classmethod
    def from_snapshot(cls, snapshot: dict[str, Any]) -> "DurableSaver":
        if snapshot.get("version") != SNAPSHOT_VERSION:
            raise ValueError("Unsupported checkpoint snapshot version.")
        saver = cls()
        thread_id = snapshot["thread_id"]
        for namespace, checkpoint_id, checkpoint, metadata, parent in snapshot["storage"]:
            saver.storage[thread_id][namespace][checkpoint_id] = (_untyped(checkpoint), _untyped(metadata), parent)
        writes: defaultdict = saver.writes
        for namespace, checkpoint_id, task_id, index, channel, value, task_path in snapshot["writes"]:
            writes[(thread_id, namespace, checkpoint_id)][(task_id, index)] = (task_id, channel, _untyped(value), task_path)
        for namespace, channel, version, value in snapshot["blobs"]:
            saver.blobs[(thread_id, namespace, channel, version)] = _untyped(value)
        return saver
