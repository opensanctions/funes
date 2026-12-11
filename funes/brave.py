"""Async client for the Brave Search web index."""

from dataclasses import dataclass
from ipaddress import ip_address

import httpx2

_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"
_RESULT_COUNT = 6


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    description: str


class BraveSearch:
    def __init__(self, client: httpx2.AsyncClient, api_key: str) -> None:
        if not api_key.strip():
            raise ValueError("BRAVE_API_KEY is required")
        self._client = client
        self._api_key = api_key

    async def search(self, query: str) -> list[SearchResult]:
        response = await self._client.get(
            _SEARCH_URL,
            params={"q": query, "count": _RESULT_COUNT},
            headers={
                "X-Subscription-Token": self._api_key,
                "Accept": "application/json",
            },
        )
        response.raise_for_status()
        results = response.json().get("web", {}).get("results", [])
        return [
            SearchResult(
                title=result["title"],
                url=result["url"],
                description=result.get("description", ""),
            )
            for result in results
            if _is_public_web_url(result["url"])
        ]


def _is_public_web_url(value: str) -> bool:
    """Filter obvious non-public destinations without resolving DNS."""
    try:
        url = httpx2.URL(value)
    except httpx2.InvalidURL:
        return False
    if url.scheme not in {"http", "https"} or not url.host or url.userinfo:
        return False

    host = url.host.rstrip(".")
    if "%" in host or "\\" in value:
        return False
    try:
        address = ip_address(host)
    except ValueError:
        tld = host.rsplit(".", 1)[-1]
        # Browsers can interpret numeric hostnames as noncanonical IPv4.
        return (
            "." in host
            and tld not in {"local", "localhost", "internal"}
            and not tld.isdigit()
            and not tld.startswith("0x")
        )
    return address.is_global and not address.is_multicast
