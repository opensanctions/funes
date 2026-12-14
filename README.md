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

## Extract from saved pages

Set `MODEL` and its provider credentials in `.env`. Extraction reads only the
JSONL file, not the browser, original URLs or snapshot archives. To compare
models, reuse that file and redirect each run to a different results file.

```sh
uv run --env-file .env funes extract-holders storage/hio-50/captures.jsonl > storage/hio-50/holders.jsonl
```

Each JSONL result identifies the configured model, position, URL and snapshot,
with one outcome:

- `hit`: a `tenures` list at the page's level of detail. Separate periods of
  service get separate entries, including explicitly dated reappointments and
  re-elections. If the page gives only an overall period for consecutive terms,
  keep that period together. Each entry has a `name`, `start_date`, `end_date`,
  `status` and a nonempty `evidence` list of quotations. Date ranges are split
  into their endpoints.
  Status (`former`, `current` or `future`) is relative to the source, not today.
  Unknown dates and status are `null`; missing dates never exclude a holder.
- `miss`: the page provides no evidence of a holder, or the source is unavailable
  (for example, a not-found page or a required login).
- `broken`: the captured page is unusable, and a fresh capture might help.

Funes checks that each quotation occurs verbatim in the frozen Markdown and
that the name and each supplied date occur in that tenure's quotations. They
can appear in different passages, for example a heading and a paragraph. These
checks verify text, not its interpretation. The agent gets one retry for invalid
output; a persistent failure stops extraction rather than producing a `miss`.

Missing renders are `broken` without a model call. Infrastructure and model
errors stop the command rather than being reported as page outcomes. Both
steps write one record at a time, so completed records survive an interruption.
