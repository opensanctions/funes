"""Command-line entry point for office resolution."""

import asyncio
from pathlib import Path

import click
import httpx2

from funes.brave import BraveSearch
from funes.config import load_config
from funes.resolve import resolve_office
from funes.targets import load_targets


@click.group()
def cli() -> None:
    """Find concrete public offices and source URLs."""


@cli.command("resolve-offices")
@click.argument(
    "targets", type=click.Path(exists=True, dir_okay=False, path_type=Path)
)
def resolve_offices(targets: Path) -> None:
    """Resolve each target from a YAML list and emit one JSON record per line."""
    offices = load_targets(targets)
    config = load_config()

    async def run() -> None:
        async with httpx2.AsyncClient(timeout=20.0) as client:
            search = BraveSearch(client, config.brave_api_key)
            for target in offices:
                resolution = await resolve_office(
                    target, search=search, model=config.model
                )
                click.echo(resolution.model_dump_json())

    asyncio.run(run())
