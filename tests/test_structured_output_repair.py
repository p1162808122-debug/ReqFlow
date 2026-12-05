import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage

from app.harness.structured import invoke_structured_with_repair


class FakeChain:
    def __init__(self, results):
        self.results = list(results)
        self.calls = 0

    def invoke(self, messages):
        self.calls += 1
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def test_structured_output_schema_error_gets_bounded_repair_prompt():
    chain = FakeChain([
        OutputParserException("Failed to parse. Got: 1 validation error for TechnicalDesign\nfield required"),
        {"valid": True},
    ])
    messages = [HumanMessage(content="create a design")]

    result = invoke_structured_with_repair(chain, messages, schema_name="TechnicalDesign", max_repair_attempts=1)

    assert result == {"valid": True}
    assert chain.calls == 2
    assert len(messages) == 2
    assert "field required" in messages[-1].content


def test_structured_output_stops_after_repair_budget():
    failure = OutputParserException("1 validation error for TechnicalDesign\nfield required")
    chain = FakeChain([failure, failure])
    messages = [HumanMessage(content="create a design")]

    with pytest.raises(OutputParserException):
        invoke_structured_with_repair(chain, messages, schema_name="TechnicalDesign", max_repair_attempts=1)

    assert chain.calls == 2
    assert len(messages) == 2


def test_provider_errors_are_not_retried_as_schema_repairs():
    chain = FakeChain([TimeoutError("provider timeout")])
    messages = [HumanMessage(content="create a design")]

    with pytest.raises(TimeoutError, match="provider timeout"):
        invoke_structured_with_repair(chain, messages, schema_name="TechnicalDesign", max_repair_attempts=2)

    assert chain.calls == 1
    assert len(messages) == 1


def test_none_structured_output_gets_bounded_repair():
    chain = FakeChain([None, {"valid": True}])
    messages = [HumanMessage(content="create a design")]

    result = invoke_structured_with_repair(
        chain, messages, schema_name="ClarifiedRequirement", max_repair_attempts=1
    )

    assert result == {"valid": True}
    assert chain.calls == 2
    assert len(messages) == 2
    assert "no structured output" in messages[-1].content


def test_none_structured_output_stops_after_repair_budget():
    chain = FakeChain([None, None])
    messages = [HumanMessage(content="create a design")]

    with pytest.raises(OutputParserException, match="ClarifiedRequirement"):
        invoke_structured_with_repair(
            chain, messages, schema_name="ClarifiedRequirement", max_repair_attempts=1
        )

    assert chain.calls == 2
    assert len(messages) == 2
