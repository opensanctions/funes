"""Configuration for the capture and extraction commands."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    browser_ws_url: str | None
    model: str | None


def load_config() -> Config:
    return Config(
        browser_ws_url=os.environ.get("PRAVDA_BROWSER_WS_URL"),
        model=os.environ.get("MODEL"),
    )
