import asyncio
import json
from uuid import uuid4

import pytest
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart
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


def answer(info, tenures, extra):
    args = {"tenures": tenures, "additional_evidence": extra}
    return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])


def test_union_is_blind_ordered_within_snapshot_and_attributed_by_field():
    first = capture("Director-General: Sam.\nSam took office in 2020.\nUnrelated.")
    second = capture("## Sam Example\nShe left in June 2024.")
    results = [
        extract(second, "She left in June 2024."),
        extract(first, "Sam took office", "Director-General: Sam."),
        extract(
            first, "took office in 2020.", "Director-General: Sam.", model="extractor-b"
        ),
    ]
    tenures = [
        {
            "holder": {"value": "Sam Example", "evidence": [1, 4]},
            "start_date": {"value": "2020", "evidence": [2]},
            "end_date": {"value": "2024-06", "evidence": [3, 4]},
        }
    ]
    extra = [{"source_id": 2, "id": 4, "quotation": "## Sam Example"}]

    def reconstruct(messages, info):
        if len(messages) == 1:
            prompt = messages[0].parts[0].content
            assert first.position in prompt
            assert "extractor-" not in prompt + info.instructions
            assert "Sam Example" not in prompt
            assert json.loads(prompt.split("Passages:\n")[1]) == [
                {"id": 1, "source_id": 1, "quotation": "Director-General: Sam."},
                {"id": 2, "source_id": 1, "quotation": "Sam took office in 2020."},
                {"id": 3, "source_id": 2, "quotation": "She left in June 2024."},
            ]
            return ModelResponse(
                parts=[ToolCallPart("load_snapshot", {"source_id": 2})]
            )
        tool = messages[-1].parts[0]
        assert isinstance(tool, ToolReturnPart) and tool.content == second.markdown
        return answer(info, tenures, extra)

    result = run([first, second], results, reconstruct)
    assert result.sources == {1: first.snapshot_id, 2: second.snapshot_id}
    assert result.snapshots_loaded == [2]
    assert result.model_dump()["additional_evidence"] == extra
    assert result.model_dump()["tenures"] == tenures


@pytest.mark.parametrize(
    "error", ["unknown", "unread", "collision", "fabricated", "date"]
)
def test_rejects_unsupported_citations_and_impossible_dates(error):
    page = capture("## Sam\nDirector since 2024.")
    extra = {"source_id": 1, "id": 2, "quotation": "## Sam"}
    tenure = {
        "holder": {"value": "Sam", "evidence": [2]},
        "start_date": {"value": "2024", "evidence": [1]},
        "end_date": None,
    }
    if error == "unknown":
        tenure["start_date"]["evidence"] = [3]
    if error == "collision":
        extra["id"] = 1
        tenure["holder"]["evidence"] = [1]
    if error == "fabricated":
        extra["quotation"] = "# Sam Example"
    if error == "date":
        tenure["start_date"]["value"] = "2024-02-31"

    def reconstruct(messages, info):
        if len(messages) == 1 and error != "unread":
            return ModelResponse(
                parts=[ToolCallPart("load_snapshot", {"source_id": 1})]
            )
        return answer(info, [tenure], [extra])

    with pytest.raises(UnexpectedModelBehavior):
        run([page], [extract(page, "Director since 2024.")], reconstruct)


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
