"""Command-line entry point for Funes."""

import asyncio
from argparse import ArgumentParser
from pathlib import Path

from pravda import Pravda, Storage

from funes.config import load_config
from funes.extract import extract_holders, load_positions


def cli() -> None:
    parser = ArgumentParser(
        prog="funes", description="Extract public position holders."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser(
        "extract-holders", help="Extract holders from the supplied source pages."
    )
    extract.add_argument(
        "positions", type=Path, help="YAML list of positions and URLs."
    )
    extract.add_argument(
        "--capture-dir",
        type=Path,
        default=Path("storage/holder-extraction"),
        help="Directory for snapshots and page artifacts (default: %(default)s).",
    )
    args = parser.parse_args()
    asyncio.run(run_extraction(args.positions, args.capture_dir))


async def run_extraction(positions_path: Path, capture_dir: Path) -> None:
    positions = load_positions(positions_path)
    config = load_config()
    storage = Storage.from_url(str(capture_dir / "artifacts"))
    pravda = Pravda(config.browser_ws_url, storage)
    async for result in extract_holders(
        positions,
        capture=pravda.capture,
        storage=storage,
        snapshot_dir=capture_dir / "snapshots",
        model=config.model,
    ):
        print(result.model_dump_json(), flush=True)
