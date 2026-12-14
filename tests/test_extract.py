import asyncio
import json
import shutil
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pravda import InfrastructureError, Snapshot, Storage
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior
from pydantic_ai.messages import ModelResponse, ToolCallPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel

from funes.capture import capture_pages, load_positions
from funes.extract import extract_holders, extraction_agent


def capture_page(tmp_path, *, html, status, error=None):
    storage = Storage.from_url(str(tmp_path / "artifacts"))
    snapshot_id = uuid4()

    async def capture(url):
        assert url == "https://example.org/leaders"
        rendered = None
        if html is not None:
            rendered = await storage.put_artifact(html.encode(), "html", url)
        return Snapshot(
            id=snapshot_id,
            url=url,
            final_url="https://example.org/leadership",
            captured_at=datetime(2026, 12, 1, tzinfo=UTC),
            http_status=status,
            error=error,
            rendered_html=rendered,
            http_archive=None,
        )

    seeds = tmp_path / "positions.yaml"
    seeds.write_text(
        "- position: Director-General of the Example Council\n"
        "  urls: [https://example.org/leaders]\n",
        encoding="utf-8",
    )

    manifest = asyncio.run(
        capture_pages(
            load_positions(seeds), capture=capture, storage=storage, output_dir=tmp_path
        )
    )
    return manifest, snapshot_id


def user_prompt(messages):
    [prompt] = [
        part.content
        for message in messages
        for part in message.parts
        if isinstance(part, UserPromptPart)
    ]
    return prompt


async def replay(manifest, model="test"):
    return [result async for result in extract_holders(manifest, model=model)]


@pytest.mark.parametrize(
    ("status", "error", "html", "expected_markdown", "tool", "args"),
    [
        pytest.param(
            200,
            "Page.wait_for_load_state: Timeout 15000ms exceeded.",
            "<h1>Director-General</h1><p>Sam Example took office in 2024.</p>",
            "# Director-General\n\nSam Example took office in 2024.",
            "hit",
            {
                "tenures": [
                    {
                        "name": "Sam Example",
                        "start_date": "2024",
                        "evidence": ["Sam Example took office in 2024."],
                    }
                ]
            },
            id="navigation-timeout-with-html",
        ),
        pytest.param(
            200,
            None,
            "<p>Sam Example served in 2020–2024 and is now serving a second term. "
            "Alex Example will succeed Sam.</p>",
            "Sam Example served in 2020–2024 and is now serving a second term. "
            "Alex Example will succeed Sam.",
            "hit",
            {
                "tenures": [
                    {
                        "name": "Sam Example",
                        "start_date": "2020",
                        "end_date": "2024",
                        "status": "former",
                        "evidence": ["Sam Example served in 2020–2024"],
                    },
                    {
                        "name": "Sam Example",
                        "status": "current",
                        "evidence": [
                            "Sam Example served in 2020–2024 and is now serving a second term."
                        ],
                    },
                    {
                        "name": "Alex Example",
                        "status": "future",
                        "evidence": ["Alex Example will succeed Sam."],
                    },
                ]
            },
            id="separate-terms-and-undated-successor",
        ),
        pytest.param(
            404,
            None,
            "<h1>Page not found</h1>",
            "# Page not found",
            "miss",
            {"reason": "The source returns a not-found page."},
            id="rendered-404",
        ),
        pytest.param(
            200,
            None,
            "<h1>Checking your browser</h1>",
            "# Checking your browser",
            "broken",
            {"reason": "A browser challenge blocked the page content."},
            id="model-reports-broken",
        ),
    ],
)
def test_rendered_snapshot_goes_to_agent(
    tmp_path, status, error, html, expected_markdown, tool, args
):
    manifest, snapshot_id = capture_page(
        tmp_path, html=html, status=status, error=error
    )

    def extract(messages, info):
        assert (
            "Target position: Director-General of the Example Council"
            in info.instructions
        )
        assert not info.function_tools
        assert user_prompt(messages) == f"HTTP status: {status}\n\n{expected_markdown}"
        return ModelResponse(parts=[ToolCallPart(tool, args)])

    with extraction_agent.override(model=FunctionModel(extract)):
        [result] = asyncio.run(replay(manifest))

    assert result.snapshot_id == snapshot_id
    assert result.model == "test"
    assert result.position == "Director-General of the Example Council"
    assert result.url == "https://example.org/leaders"
    assert result.outcome.model_dump(exclude_none=True) == {"kind": tool, **args}
    if error is not None:
        snapshot_file = tmp_path / "snapshots" / f"{snapshot_id}.json"
        snapshot = json.loads(snapshot_file.read_text())
        assert snapshot["final_url"] == "https://example.org/leadership"
        assert snapshot["error"] == error
        assert json.loads(manifest.read_text())["error"] == error


@pytest.mark.parametrize(
    "invalid",
    [
        {"evidence": ["Sam Example served from 2020 to 2024."]},
        {"name": "Alex Example"},
        {"start_date": "2018"},
        {"end_date": "2019"},
    ],
)
def test_corrects_unsupported_tenure_even_if_values_occur_elsewhere(tmp_path, invalid):
    manifest, _ = capture_page(
        tmp_path,
        status=200,
        html=(
            "<h2>Sam Example</h2><p>She served from 2020 to 2024.</p>"
            "<p>Alex Example served from 2018 to 2019.</p>"
        ),
    )
    sam = {
        "name": "Sam Example",
        "start_date": "2020",
        "end_date": "2024",
        "evidence": ["## Sam Example", "She served from 2020 to 2024."],
    }
    alex = {
        "name": "Alex Example",
        "start_date": "2018",
        "end_date": "2019",
        "evidence": ["Alex Example served from 2018 to 2019."],
    }
    answers = iter([sam | invalid, sam])

    def extract(_messages, _info):
        return ModelResponse(
            parts=[ToolCallPart("hit", {"tenures": [next(answers), alex]})]
        )

    with extraction_agent.override(model=FunctionModel(extract)):
        [result] = asyncio.run(replay(manifest))
    assert result.outcome.model_dump(exclude_none=True)["tenures"] == [sam, alex]


def test_persistent_evidence_failure_is_not_a_page_outcome(tmp_path):
    manifest, _ = capture_page(tmp_path, status=200, html="<p>Sam Example</p>")

    def extract(_messages, _info):
        tenure = {
            "name": "Sam Example",
            "evidence": ["Sam Example", "HTTP status: 200"],
        }
        return ModelResponse(parts=[ToolCallPart("hit", {"tenures": [tenure]})])

    with (
        extraction_agent.override(model=FunctionModel(extract)),
        pytest.raises(UnexpectedModelBehavior),
    ):
        asyncio.run(replay(manifest))


def test_missing_render_is_broken_without_calling_the_agent(tmp_path):
    manifest, snapshot_id = capture_page(
        tmp_path, html=None, status=None, error="Capture timed out"
    )
    assert json.loads(manifest.read_text())["markdown"] is None

    def unexpected_call(_messages, _info):
        pytest.fail("The agent must not run without rendered HTML")

    with extraction_agent.override(model=FunctionModel(unexpected_call)):
        [result] = asyncio.run(replay(manifest))

    assert result.snapshot_id == snapshot_id
    assert result.outcome.model_dump() == {
        "kind": "broken",
        "reason": "Capture timed out",
    }


def test_model_error_escapes_extraction_without_a_page_outcome(tmp_path):
    manifest, _ = capture_page(tmp_path, html="<h1>Commission</h1>", status=200)
    failure = ModelHTTPError(503, model_name="test")

    def unavailable(_messages, _info):
        raise failure

    async def first_result():
        return await anext(extract_holders(manifest, model="test"))

    with (
        extraction_agent.override(model=FunctionModel(unavailable)),
        pytest.raises(ModelHTTPError) as raised,
    ):
        asyncio.run(first_result())
    assert raised.value is failure


def test_interrupted_capture_leaves_completed_work_for_manifest_only_replay(tmp_path):
    seeds = tmp_path / "positions.yaml"
    seeds.write_text(
        "- position: Commissioner\n"
        "  urls: [https://example.org/current, https://example.org/former]\n",
        encoding="utf-8",
    )
    positions = load_positions(seeds)
    artifacts = tmp_path / "artifacts"
    snapshots = tmp_path / "snapshots"
    storage = Storage.from_url(str(artifacts))
    snapshot_id = uuid4()
    requests = []

    async def capture(url):
        requests.append(url)
        if url.endswith("/former"):
            raise InfrastructureError("Browser disconnected")
        return Snapshot(
            id=snapshot_id,
            url=url,
            final_url=url,
            captured_at=datetime(2026, 12, 1, tzinfo=UTC),
            http_status=200,
            error=None,
            rendered_html=await storage.put_artifact(
                b"<h1>Commission</h1>", "html", url
            ),
            http_archive=None,
        )

    def freeze():
        asyncio.run(
            capture_pages(
                positions, capture=capture, storage=storage, output_dir=tmp_path
            )
        )

    with pytest.raises(InfrastructureError, match="Browser disconnected"):
        freeze()

    manifest = tmp_path / "captures.jsonl"
    saved = manifest.read_text(encoding="utf-8")
    page = json.loads(saved)
    assert page["url"] == "https://example.org/current"
    assert page["markdown"] == "# Commission"
    assert list(snapshots.iterdir()) == [snapshots / f"{snapshot_id}.json"]

    with pytest.raises(FileExistsError):
        freeze()
    assert requests == ["https://example.org/current", "https://example.org/former"]
    assert manifest.read_text(encoding="utf-8") == saved

    shutil.rmtree(snapshots)
    shutil.rmtree(artifacts)
    seeds.unlink()
    prompts = []

    def extract(messages, _info):
        prompts.append(user_prompt(messages))
        return ModelResponse(parts=[ToolCallPart("miss", {"reason": "No name."})])

    with extraction_agent.override(model=FunctionModel(extract)):
        for model in ("first", "second"):
            [result] = asyncio.run(replay(manifest, model))
            assert result.model == model
            assert result.snapshot_id == snapshot_id
    assert prompts == ["HTTP status: 200\n\n# Commission"] * 2
