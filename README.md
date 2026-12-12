# Funes

Funes extracts who held a named public position from supplied source pages.
It does not search for positions or sources.

The curated list, [`datasets/positions.yaml`](datasets/positions.yaml), pairs
38 positions with 50 distinct URLs. The first four positions retain the original
seven-page baseline. Each entry has just `position` (the office name) and `urls`
(pages that name holders of that office).

The sample includes biographies, appointment announcements, current rosters
and historical lists in seven languages. It was selected for holder evidence,
not to measure how often a candidate URL turns out to be irrelevant.

The broader [HIO catalogue](datasets/hio_leadership.yaml) is reference material,
not pipeline input.

## Run extraction

Copy `.env.example` to `.env` and set your model credentials and Playwright
Chromium WebSocket endpoint (`PRAVDA_BROWSER_WS_URL`). Pravda 0.9.0 uses
Playwright 1.64.0; use a compatible browser endpoint.

```sh
uv run --env-file .env funes extract-holders datasets/positions.yaml > holders.jsonl
```

Pravda captures each supplied URL. Funes saves the full snapshot locally and
sends a Markdown representation of the rendered HTML to one Pydantic AI agent.
Each JSONL result identifies the position, URL and snapshot, with one outcome:

- `hit`: the names and any tenure dates the page supports.
- `miss`: the page provides no evidence of a holder, or the source is unavailable
  (for example, a not-found page or a required login).
- `broken`: the captured page is unusable, and a fresh capture might help.

Infrastructure and model errors stop the command rather than being reported as
page outcomes. Any results already written and snapshots already saved remain
available. Look up a result's `snapshot_id` in
`storage/holder-extraction/snapshots/`. The matching page artifacts live in
`storage/holder-extraction/artifacts/`. Use `--capture-dir` to change this
location. Keep captures local; archives can contain request and response data.
