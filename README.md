# Funes

Funes collects verbatim passages about who held a named public position and
when. It does not search for sources. A separate experimental Python API can
reconstruct tenures from those passages.

The curated list, [`datasets/positions.yaml`](datasets/positions.yaml), pairs
38 positions with 50 distinct URLs. The first four positions retain the original
seven-page baseline. Each entry has just `position` (the office name) and `urls`
(pages that name holders of that office).

The sample includes biographies, appointment announcements, current rosters
and historical lists in seven languages. It was selected for holder evidence,
not to measure how often a candidate URL turns out to be irrelevant.

The broader [HIO catalogue](datasets/hio_leadership.yaml) is reference material,
not pipeline input.

## Capture once

Copy `.env.example` to `.env` and set `PRAVDA_BROWSER_WS_URL` to a Chromium
WebSocket endpoint compatible with Playwright 1.64.0, which Pravda 0.10.0 pins.
Capture makes no model calls.

```sh
uv run --env-file .env funes capture datasets/positions.yaml storage/hio-50
```

The command prints the path to `storage/hio-50/captures.jsonl`. Each line
pairs a position and URL with the snapshot ID, HTTP status, rendered page
as Markdown, and any capture error. A missing render has `null` Markdown.
Pravda snapshots are in `snapshots/<snapshot_id>.json` and reference rendered
HTML and attached HAR request and response bodies in `artifacts/`. Keep the
capture directory private: HAR request bodies can contain credentials or
submitted form data.

Capture refuses to overwrite an existing `captures.jsonl`. Use a new directory
for a fresh run.

## Extract evidence from saved pages

Set `MODEL` and its provider credentials in `.env`. Extraction reads only the
JSONL file, not the browser, original URLs or snapshot archives. To compare
models, reuse that file and redirect each run to a different results file.

```sh
uv run --env-file .env funes extract-evidence storage/hio-50/captures.jsonl > storage/hio-50/evidence.jsonl
```

Each JSONL result identifies the configured model, position, URL and snapshot,
with one outcome:

- `hit`: a nonempty `quotations` list of passages relevant to the position.
- `miss`: no relevant evidence, or the source is unavailable (for example,
  a not-found page or a required login).
- `broken`: the captured page is unusable, and a fresh capture might help.

A passage can concern several people or require more context. For example,
a page could yield this `outcome`:

```json
{
  "kind": "hit",
  "quotations": [
    "Alex Example succeeded Sam Example as Director-General.",
    "His second mandate began the following September."
  ]
}
```

Funes stores only contiguous passages from the snapshot's Markdown. Exact
quotations pass unchanged. If only whitespace differs, Funes accepts a match
only when the same sequence of whole, whitespace-delimited tokens occurs once.
It stores the original Markdown, not the model's spacing. The agent gets one
retry for invalid output; a persistent failure stops extraction rather than
producing a `miss`.

The extractor is asked to quote visible datelines for relative dates such as
“today”. Funes does not parse publication metadata or check completeness.
The `snapshot_id` links the passages back to the full page in `captures.jsonl`.

Missing renders are `broken` without a model call. Infrastructure and model
errors stop the command rather than being reported as page outcomes. Both
steps write one record at a time, so completed records survive an interruption.

## Reconstruct one position (experimental)

Call `await funes.reconstruct.reconstruct_tenures(pages, results, model=model)`
with a list of `CapturedPage` objects for one position and `ExtractionResult`
objects for those snapshots. Supply at least one result per snapshot. You can
combine extractions from several models. Keep the same page order across runs
for stable source IDs; passage IDs are local to a reconstruction.

Funes joins results by snapshot ID, checks the position and URL, and merges
only overlapping passages within each snapshot. For repeated text it uses the
first exact occurrence. The agent sees only the position and numbered passages.
It cannot read the full snapshots, fetch new pages or see extractor identities.

Each tenure has a `holder`, `start_date` and `end_date`. Each known field has a
`value` and a list of passage IDs in `evidence`. Dates use `YYYY`, `YYYY-MM` or
`YYYY-MM-DD`; unknown dates are `null`. The agent prefers the date someone
assumed office but can use an appointment or election date when that is the
best available evidence of a term’s start.

Follow passage IDs through the result's `evidence`, then `source_id` through
`sources` to the snapshot UUID. Funes checks that citations refer to supplied
passages, not whether those passages establish the claims.
