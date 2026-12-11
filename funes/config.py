"""Office resolution configuration."""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Config:
    brave_api_key: str = field(repr=False)
    model: str


def load_config() -> Config:
    """Read required settings when the command runs, not on import."""
    return Config(
        brave_api_key=os.environ["BRAVE_API_KEY"],
        model=os.environ["MODEL"],
    )
