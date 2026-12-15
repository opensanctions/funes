"""Command-line entry point for Funes."""

import asyncio
from argparse import ArgumentParser
from pathlib import Path

from pravda import Pravda, Storage

from funes.capture import capture_pages, load_positions
from funes.config import load_config
from funes.extract import extract_evidence


def cli() -> None:
    parser = ArgumentParser(
        prog="funes", description="Collect evidence about public position holders."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser(
        "capture", help="Freeze supplied pages for extraction."
    )
    capture.add_argument(
        "positions", type=Path, help="YAML list of positions and URLs."
    )
    capture.add_argument(
        "output_dir", type=Path, help="Directory for a new capture run."
    )
    extract = commands.add_parser(
        "extract-evidence", help="Extract verbatim passages from captured pages."
    )
    extract.add_argument("captures", type=Path, help="Path to captures.jsonl.")
    args = parser.parse_args()
    config = load_config()
    if args.command == "capture":
        if not config.browser_ws_url:
            parser.error("capture requires PRAVDA_BROWSER_WS_URL")
        storage = Storage.from_url(str(args.output_dir / "artifacts"))
        pravda = Pravda(config.browser_ws_url, storage)
        manifest = asyncio.run(
            capture_pages(
                load_positions(args.positions),
                capture=pravda.capture,
                storage=storage,
                output_dir=args.output_dir,
            )
        )
        print(manifest)
    else:
        if not config.model:
            parser.error("extract-evidence requires MODEL")
        asyncio.run(run_extraction(args.captures, config.model))


async def run_extraction(captures: Path, model: str) -> None:
    async for result in extract_evidence(captures, model=model):
        print(result.model_dump_json(), flush=True)
