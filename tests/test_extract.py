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
from funes.extract import extract_evidence, extraction_agent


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
    return [result async for result in extract_evidence(manifest, model=model)]


@pytest.mark.parametrize(
    ("status", "error", "html", "expected_markdown", "tool", "args"),
    [
        pytest.param(
            200,
            "Page.wait_for_load_state: Timeout 15000ms exceeded.",
            "<h1>Director-General</h1><p>Sam Example took office in 2024.</p>",
            "# Director-General\n\nSam Example took office in 2024.",
            "hit",
            {"quotations": ["Sam Example took office in 2024."]},
            id="navigation-timeout-with-html",
        ),
        pytest.param(
            200,
            None,
            "<p>Alex Example succeeded Sam Example as Director-General.</p>"
            "<p>His second mandate began the following September.</p>",
            "Alex Example succeeded Sam Example as Director-General.\n\n"
            "His second mandate began the following September.",
            "hit",
            {
                "quotations": [
                    "Alex Example succeeded Sam Example as Director-General.",
                    "His second mandate began the following September.",
                ]
            },
            id="shared-passage-and-unresolved-reference",
        ),
        pytest.param(
            200,
            None,
            "<h2>Director-General</h2><p>She left office the following year.</p>",
            "## Director-General\n\nShe left office the following year.",
            "hit",
            {"quotations": ["She left office the following year."]},
            id="no-explicit-name-or-date",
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


def test_restores_unique_whitespace_match_from_markdown_without_retry(tmp_path):
    manifest, _ = capture_page(
        tmp_path,
        status=200,
        html="<h2>Sam Example</h2><p>Appointed&nbsp;in 2020.</p><p>Director.</p>",
    )
    answers = iter([["  ## Sam Example Appointed in\t2020. ", "Director."]])

    def extract(_messages, _info):
        return ModelResponse(parts=[ToolCallPart("hit", {"quotations": next(answers)})])

    with extraction_agent.override(model=FunctionModel(extract)):
        [result] = asyncio.run(replay(manifest))
    assert result.outcome.quotations == [
        "## Sam Example\n\nAppointed\xa0in 2020.",
        "Director.",
    ]


@pytest.mark.parametrize(
    "invalid",
    [
        "Sam Example served from 2020 to 2024.",
        "She  served from 2020 to 2025.",
        "She  served from 2020 to 2024!",
        "She  served from 2020 to 202",
        "She  served from 20 20 to 2024.",
    ],
)
def test_retries_nonverbatim_passage(tmp_path, invalid):
    manifest, _ = capture_page(
        tmp_path,
        status=200,
        html="<h2>Sam Example</h2><p>She served from 2020 to 2024.</p>",
    )
    passages = ["## Sam Example", "She served from 2020 to 2024."]
    answers = iter([[invalid], passages])

    def extract(_messages, _info):
        return ModelResponse(parts=[ToolCallPart("hit", {"quotations": next(answers)})])

    with extraction_agent.override(model=FunctionModel(extract)):
        [result] = asyncio.run(replay(manifest))
    assert result.outcome.quotations == passages


def test_retries_ambiguous_whitespace_but_accepts_repeated_exact_quote(tmp_path):
    manifest, _ = capture_page(tmp_path, status=200, html="<p>Sam Sam Sam</p>")
    answers = iter(["Sam  Sam", "Sam Sam"])

    def extract(_messages, _info):
        args = {"quotations": [next(answers)]}
        return ModelResponse(parts=[ToolCallPart("hit", args)])

    with extraction_agent.override(model=FunctionModel(extract)):
        [result] = asyncio.run(replay(manifest))
    assert result.outcome.quotations == ["Sam Sam"]
    assert list(answers) == []


def test_persistent_evidence_failure_is_not_a_page_outcome(tmp_path):
    manifest, _ = capture_page(tmp_path, status=200, html="<p>Sam Example</p>")

    def extract(_messages, _info):
        args = {"quotations": ["Sam Example", "HTTP status: 200"]}
        return ModelResponse(parts=[ToolCallPart("hit", args)])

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
        return await anext(extract_evidence(manifest, model="test"))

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
        return ModelResponse(
            parts=[ToolCallPart("miss", {"reason": "No relevant passages."})]
        )

    with extraction_agent.override(model=FunctionModel(extract)):
        for model in ("first", "second"):
            [result] = asyncio.run(replay(manifest, model))
            assert result.model == model
            assert result.snapshot_id == snapshot_id
    assert prompts == ["HTTP status: 200\n\n# Commission"] * 2
