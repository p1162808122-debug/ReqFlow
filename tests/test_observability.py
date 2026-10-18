import pytest
from langgraph.errors import GraphInterrupt

from app.core.observability import trace_node


def test_langgraph_interrupt_is_not_counted_as_node_error():
    state = {"task_id": "task-test", "metadata": {"metrics": {"node_error_count": 0}}}

    def interrupted(_state):
        raise GraphInterrupt()

    with pytest.raises(GraphInterrupt):
        trace_node("human_approval", llm_calls=0)(interrupted)(state)

    assert state["metadata"]["metrics"]["node_error_count"] == 0


def test_regular_node_exception_is_still_counted_as_node_error():
    state = {"task_id": "task-test", "metadata": {"metrics": {"node_error_count": 0}}}

    def broken(_state):
        raise ValueError("invalid output")

    with pytest.raises(ValueError, match="invalid output"):
        trace_node("engineer")(broken)(state)

    assert state["metadata"]["metrics"]["node_error_count"] == 1
