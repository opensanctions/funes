"""Capture source pages and freeze the evidence for later extraction runs."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated
from uuid import UUID

import yaml
from markdownify import markdownify
from pravda import Snapshot, Storage
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    TypeAdapter,
)


class PositionSeed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    urls: list[HttpUrl] = Field(min_length=1)


class CapturedPage(BaseModel):
    position: str
    url: str
    snapshot_id: UUID
    http_status: int | None
    markdown: str | None
    error: str | None


def load_positions(path: Path) -> list[PositionSeed]:
    return TypeAdapter(list[PositionSeed]).validate_python(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )


async def capture_pages(
    positions: list[PositionSeed],
    *,
    capture: Callable[[str], Awaitable[Snapshot]],
    storage: Storage,
    output_dir: Path,
) -> Path:
    snapshot_dir = output_dir / "snapshots"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    snapshots = TypeAdapter(Snapshot)
    manifest = output_dir / "captures.jsonl"
    with manifest.open("x", encoding="utf-8") as stream:
        for seed in positions:
            for source in seed.urls:
                url = str(source)
                snapshot = await capture(url)
                (snapshot_dir / f"{snapshot.id}.json").write_bytes(
                    snapshots.dump_json(snapshot)
                )
                markdown = None
                if snapshot.rendered_html is not None:
                    html = await storage.read_artifact(snapshot.rendered_html)
                    markdown = markdownify(html.decode(), heading_style="ATX").strip()
                page = CapturedPage(
                    position=seed.position,
                    url=url,
                    snapshot_id=snapshot.id,
                    http_status=snapshot.http_status,
                    markdown=markdown,
                    error=snapshot.error,
                )
                print(page.model_dump_json(), file=stream, flush=True)
    return manifest
