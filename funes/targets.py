"""Read an explicit YAML list of office discovery targets."""

from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

import yaml
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    field_validator,
)

_Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class OfficeTarget(BaseModel):
    """An office to look for; title hints are search terms, not verified titles."""

    model_config = ConfigDict(strict=True, extra="forbid")

    id: _Label
    body: _Label
    role: _Label
    title_hints: list[_Label] = Field(default_factory=list)
    seed_urls: list[str] = Field(default_factory=list)

    @field_validator("seed_urls")
    @classmethod
    def validate_seed_urls(cls, urls: list[str]) -> list[str]:
        for url in urls:
            if (
                not url.isprintable()
                or " " in url
                or "\\" in url
                or not urlsplit(url).netloc
            ):
                raise ValueError(f"invalid HTTP(S) seed URL: {url!r}")
            # Validate without storing Pydantic's normalized URL.
            AnyHttpUrl(url)
        return urls


def load_targets(path: Path) -> list[OfficeTarget]:
    """Read only the specified file, preserving target order and URL spelling."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{path} must contain a non-empty YAML list of office targets")

    targets = TypeAdapter(list[OfficeTarget]).validate_python(raw)
    seen: set[str] = set()
    for target in targets:
        if target.id in seen:
            raise ValueError(f"{path} contains duplicate office target ID: {target.id!r}")
        seen.add(target.id)
    return targets
