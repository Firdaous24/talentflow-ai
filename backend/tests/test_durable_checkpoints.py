"""Unit tests of the persisted LangGraph checkpoints (phase 9): a thread exported after a
real interrupt, serialized to JSON and imported into a brand-new saver (as after a
restart) resumes with `Command(resume=...)` exactly where it stopped."""

import json
from typing import TypedDict

import pytest
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.agents.durable import SNAPSHOT_VERSION, DurableSaver
from app.storage.workflows import steps


class State(TypedDict, total=False):
    log: list[str]
    answer: dict


def build(saver):
    def prepare(state):
        return {"log": [*state.get("log", []), "prepared"]}

    def review(state):
        answer = interrupt({"question": "acknowledge?"})
        return {"answer": answer, "log": [*state["log"], "reviewed"]}

    def report(state):
        return {"log": [*state["log"], "reported"]}

    builder = StateGraph(State)
    builder.add_node("prepare", prepare)
    builder.add_node("review", review)
    builder.add_node("report", report)
    builder.add_edge(START, "prepare")
    builder.add_edge("prepare", "review")
    builder.add_edge("review", "report")
    builder.add_edge("report", END)
    return builder.compile(checkpointer=saver)


CONFIG = {"configurable": {"thread_id": "thread-1"}}


def test_a_thread_resumes_after_export_json_and_import_into_a_new_saver():
    first = DurableSaver()
    graph = build(first)
    graph.invoke({"log": []}, CONFIG)
    assert graph.get_state(CONFIG).next == ("review",)
    snapshot = json.loads(json.dumps(first.export_thread("thread-1")))  # Stored as JSON, nothing pickled.
    assert snapshot["version"] == SNAPSHOT_VERSION and snapshot["storage"] and snapshot["writes"]

    restored = DurableSaver.from_snapshot(snapshot)
    resumed = build(restored)
    paused = resumed.get_state(CONFIG)
    assert paused.next == ("review",)
    assert paused.tasks[0].interrupts[0].value == {"question": "acknowledge?"}
    resumed.invoke(Command(resume={"acknowledged": True}), CONFIG)
    final = resumed.get_state(CONFIG)
    assert final.next == ()
    assert final.values == {"log": ["prepared", "reviewed", "reported"], "answer": {"acknowledged": True}}


def test_export_only_contains_the_requested_thread():
    saver = DurableSaver()
    graph = build(saver)
    graph.invoke({"log": []}, CONFIG)
    graph.invoke({"log": []}, {"configurable": {"thread_id": "thread-2"}})
    snapshot = saver.export_thread("thread-1")
    assert snapshot["thread_id"] == "thread-1"
    restored = DurableSaver.from_snapshot(snapshot)
    assert set(restored.storage) == {"thread-1"}
    assert {key[0] for key in restored.writes} <= {"thread-1"}


def test_unknown_snapshot_versions_are_refused():
    with pytest.raises(ValueError):
        DurableSaver.from_snapshot({"version": 99, "thread_id": "t", "storage": [], "writes": [], "blobs": []})


def test_steps_follow_the_graph_trace_only():
    waiting = {"status": "waiting_for_review", "current_node": "human_review", "completed_nodes": ["intake_validation", "candidate_preparation", "job_preparation", "evidence_comparison", "evidence_verification"]}
    assert [step["status"] for step in steps(waiting)] == ["completed"] * 5 + ["waiting_for_review", "pending"]
    blocked = {"status": "blocked", "current_node": "intake_validation", "completed_nodes": []}
    assert [step["status"] for step in steps(blocked)] == ["failed"] + ["pending"] * 6
    cancelled = {**waiting, "status": "cancelled"}
    assert [step["status"] for step in steps(cancelled)][-2:] == ["cancelled", "cancelled"]
