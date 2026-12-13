import asyncio
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pravda import InfrastructureError, Snapshot, Storage
from pydantic_ai.messages import ModelResponse, ToolCallPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel

from funes.capture import capture_pages, load_positions
from funes.extract import extract_holders, extraction_agent


def run_pipeline(tmp_path, capture, storage):
    seeds = tmp_path / "positions.yaml"
    seeds.write_text(
        "- position: Director-General of the Example Council\n"
        "  urls: [https://example.org/leaders]\n",
        encoding="utf-8",
    )

    async def collect():
        manifest = await capture_pages(
            load_positions(seeds), capture=capture, storage=storage, output_dir=tmp_path
        )
        return [result async for result in extract_holders(manifest, model="test")]

    return asyncio.run(collect())


@pytest.mark.parametrize(
    ("status", "error", "html", "expected_markdown", "tool", "args"),
    [
        (
            200,
            None,
            (
                "<h1>Former Directors-General</h1><table><tr><th>Name</th><th>Since</th></tr>"
                "<tr><td>Alex Example</td><td>2018</td></tr></table>"
            ),
            "| Alex Example | 2018 |",
            "hit",
            {"holders": [{"name": "Alex Example", "start_date": "2018"}]},
        ),
        pytest.param(
            200,
            "Page.wait_for_load_state: Timeout 15000ms exceeded.",
            "<h1>Director-General</h1><p>Sam Example took office in 2024.</p>",
            "# Director-General\n\nSam Example took office in 2024.",
            "hit",
            {"holders": [{"name": "Sam Example", "start_date": "2024"}]},
            id="navigation-timeout-with-html",
        ),
        (
            200,
            None,
            "<h1>About the council</h1><p>The council's offices are open daily.</p>",
            "# About the council",
            "miss",
            {"reason": "The page gives the council's hours but names no holders."},
        ),
        (
            404,
            None,
            "<h1>Page not found</h1>",
            "# Page not found",
            "miss",
            {"reason": "The source returns a not-found page."},
        ),
        (
            200,
            None,
            "<h1>Checking your browser</h1>",
            "# Checking your browser",
            "broken",
            {"reason": "A browser challenge blocked the page content."},
        ),
    ],
)
def test_rendered_snapshot_is_saved_and_markdown_goes_to_agent(
    tmp_path, status, error, html, expected_markdown, tool, args
):
    storage = Storage.from_url(str(tmp_path / "artifacts"))
    snapshot_id = uuid4()
    snapshot_file = tmp_path / "snapshots" / f"{snapshot_id}.json"
    archive = {"log": {"entries": [{"request": {"url": "https://example.org/"}}]}}

    async def capture(url):
        assert url == "https://example.org/leaders"
        return Snapshot(
            id=snapshot_id,
            url=url,
            final_url="https://example.org/leadership",
            captured_at=datetime(2026, 12, 1, tzinfo=UTC),
            http_status=status,
            error=error,
            rendered_html=await storage.put_artifact(html.encode(), "html", url),
            http_archive=archive,
        )

    def extract(messages, info):
        assert snapshot_file.exists()
        assert (
            "Target position: Director-General of the Example Council"
            in info.instructions
        )
        assert not info.function_tools
        [prompt] = [
            part.content
            for message in messages
            for part in message.parts
            if isinstance(part, UserPromptPart)
        ]
        assert expected_markdown in prompt
        assert f"HTTP status: {status}" in prompt
        assert html not in prompt
        return ModelResponse(parts=[ToolCallPart(tool, args)])

    with extraction_agent.override(model=FunctionModel(extract)):
        [result] = run_pipeline(tmp_path, capture, storage)

    assert result.snapshot_id == snapshot_id
    assert result.model == "test"
    assert result.position == "Director-General of the Example Council"
    assert result.url == "https://example.org/leaders"
    snapshot = json.loads(snapshot_file.read_text())
    assert snapshot["final_url"] == "https://example.org/leadership"
    assert snapshot["http_status"] == status
    assert snapshot["captured_at"] == "2026-12-01T00:00:00Z"
    assert snapshot["error"] == error
    assert snapshot["http_archive"] == archive
    assert (
        asyncio.run(storage.read_artifact(snapshot["rendered_html"])) == html.encode()
    )
    assert json.loads((tmp_path / "captures.jsonl").read_text())["error"] == error
    expected_outcome = {"kind": tool, **args}
    if tool == "hit":
        expected_outcome["holders"] = [dict(args["holders"][0], end_date=None)]
    assert result.outcome.model_dump() == expected_outcome


def test_failed_capture_is_saved_without_calling_the_agent(tmp_path):
    storage = Storage.from_url(str(tmp_path / "artifacts"))
    snapshot_id = uuid4()

    async def capture(url):
        return Snapshot(
            id=snapshot_id,
            url=url,
            final_url=None,
            captured_at=datetime(2026, 12, 1, tzinfo=UTC),
            http_status=None,
            error="Capture timed out",
            rendered_html=None,
            http_archive=None,
        )

    def unexpected_call(messages, info):
        pytest.fail("The agent must not run without rendered HTML")

    with extraction_agent.override(model=FunctionModel(unexpected_call)):
        [result] = run_pipeline(tmp_path, capture, storage)

    assert result.snapshot_id == snapshot_id
    assert result.outcome.model_dump() == {
        "kind": "broken",
        "reason": "Capture timed out",
    }
    snapshot_file = tmp_path / "snapshots" / f"{snapshot_id}.json"
    assert json.loads(snapshot_file.read_text())["error"] == "Capture timed out"


def test_capture_infrastructure_error_remains_a_run_error(tmp_path):
    async def capture(url):
        raise InfrastructureError("Browser endpoint unavailable")

    storage = Storage.from_url(str(tmp_path / "artifacts"))
    with pytest.raises(InfrastructureError, match="Browser endpoint unavailable"):
        run_pipeline(tmp_path, capture, storage)
    assert not list((tmp_path / "snapshots").iterdir())


def test_manifest_can_be_replayed_without_recapture_after_interruption(tmp_path):
    seeds = tmp_path / "positions.yaml"
    seeds.write_text(
        "- position: Commissioner\n"
        "  urls: [https://example.org/current, https://example.org/former]\n",
        encoding="utf-8",
    )
    positions = load_positions(seeds)
    storage = Storage.from_url(str(tmp_path / "artifacts"))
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

    async def freeze():
        await capture_pages(
            positions, capture=capture, storage=storage, output_dir=tmp_path
        )

    with pytest.raises(InfrastructureError, match="disconnected"):
        asyncio.run(freeze())
    with pytest.raises(FileExistsError):
        asyncio.run(freeze())
    assert requests == ["https://example.org/current", "https://example.org/former"]

    manifest = tmp_path / "captures.jsonl"
    assert json.loads(manifest.read_text())["markdown"] == "# Commission"
    next((tmp_path / "artifacts").rglob("*.html")).unlink()
    prompts = []

    def extract(messages, info):
        prompts.extend(
            part.content
            for message in messages
            for part in message.parts
            if isinstance(part, UserPromptPart)
        )
        return ModelResponse(parts=[ToolCallPart("miss", {"reason": "No name."})])

    async def replay(model):
        return [result async for result in extract_holders(manifest, model=model)]

    with extraction_agent.override(model=FunctionModel(extract)):
        for model in ("first", "second"):
            [result] = asyncio.run(replay(model))
            assert result.model == model
            assert result.snapshot_id == snapshot_id
    assert prompts == ["HTTP status: 200\n\n# Commission"] * 2
