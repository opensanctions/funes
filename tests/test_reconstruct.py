import asyncio
import json
from uuid import uuid4

import pytest
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from funes.capture import CapturedPage
from funes.extract import ExtractionResult, Hit, Miss
from funes.reconstruct import reconstruct_tenures, reconstruction_agent


def capture(markdown):
    return CapturedPage(
        position="Director-General of the Example Council",
        url="https://example.org/leadership",
        snapshot_id=uuid4(),
        markdown=markdown,
        http_status=200,
        error=None,
    )


def extract(page, *quotes, model="extractor-a"):
    return ExtractionResult(
        model=model,
        position=page.position,
        url=page.url,
        snapshot_id=page.snapshot_id,
        outcome=Hit(quotations=list(quotes)) if quotes else Miss(reason="No evidence"),
    )


def run(pages, results, function):
    with reconstruction_agent.override(model=FunctionModel(function)):
        return asyncio.run(reconstruct_tenures(pages, results, model="test"))


def answer(info, tenures):
    args = {"tenures": tenures}
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])


def test_union_is_blind_ordered_within_snapshot_and_attributed_by_field():
    first = capture("Director-General: Sam.\nSam took office in 2020.\nUnrelated.")
    second = capture("## Unselected heading\nSam left in June 2024.")
    results = [
        extract(second, "Sam left in June 2024."),
        extract(first, "Sam took office", "Director-General: Sam."),
        extract(
            first, "took office in 2020.", "Director-General: Sam.", model="extractor-b"
        ),
    ]
    tenures = [
        {
            "holder": {"value": "Sam", "evidence": [1, 3]},
            "start_date": {"value": "2020", "evidence": [2]},
            "end_date": {"value": "2024-06", "evidence": [3]},
        }
    ]

    def reconstruct(messages, info):
        assert not info.function_tools
        prompt = messages[0].parts[0].content
        assert first.position in prompt
        assert "extractor-" not in prompt + info.instructions
        assert "Unselected heading" not in prompt + info.instructions
        assert json.loads(prompt.split("Passages:\n")[1]) == [
            {"id": 1, "source_id": 1, "quotation": "Director-General: Sam."},
            {"id": 2, "source_id": 1, "quotation": "Sam took office in 2020."},
            {"id": 3, "source_id": 2, "quotation": "Sam left in June 2024."},
        ]
        return answer(info, tenures)

    result = run([first, second], results, reconstruct)
    assert result.sources == {1: first.snapshot_id, 2: second.snapshot_id}
    assert result.model_dump()["tenures"] == tenures


@pytest.mark.parametrize(("start", "citation"), [("2024", 2), ("2024-02-31", 1)])
def test_rejects_unsupported_citations_and_impossible_dates(start, citation):
    page = capture("Sam has been Director since 2024.")
    tenure = {
        "holder": {"value": "Sam", "evidence": [1]},
        "start_date": {"value": start, "evidence": [citation]},
        "end_date": None,
    }

    def reconstruct(_messages, info):
        return answer(info, [tenure])

    with pytest.raises(UnexpectedModelBehavior):
        run([page], [extract(page, page.markdown)], reconstruct)


def test_no_evidence_is_distinct_from_missing_or_mismatched_inputs():
    def unexpected_call(_messages, _info):
        pytest.fail("No model call expected")

    page = capture("Unrelated")
    assert run([page], [extract(page)], unexpected_call).tenures == []
    with pytest.raises(ValueError, match="Missing extraction"):
        run([page], [], unexpected_call)
    with pytest.raises(ValueError, match="does not match"):
        run([page], [extract(capture("Unrelated"))], unexpected_call)
    with pytest.raises(ValueError, match="substring"):
        run([page], [extract(page, "Not on this page")], unexpected_call)
