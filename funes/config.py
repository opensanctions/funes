"""Configuration for the extraction command."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    browser_ws_url: str
    model: str


def load_config() -> Config:
    return Config(
        browser_ws_url=os.environ["PRAVDA_BROWSER_WS_URL"],
        model=os.environ["MODEL"],
    )
