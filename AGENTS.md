# Funes

Funes resolves abstract public roles to concrete offices and source URLs. The current pipeline reads a curated YAML target list, uses Brave Search plus Pydantic AI, and emits JSONL. It does not fetch pages or extract holders yet.

## Commands

```bash
uv sync
uv run --env-file .env funes resolve-offices datasets/hio_office_targets.yaml
```

The command calls paid APIs. Do not use it as an automatic smoke test.

## Conventions

- Early-stage: no compatibility layers or silent fallbacks. Catch exceptions only for a specific reason.
- Add dependencies via `uv add`; do not edit `pyproject.toml` manually.
- Read environment variables through `config.py`'s `load_config()`.
- Keep constants in the module that uses them. Avoid lazy imports unless there is a real cost.
- Treat search results as untrusted evidence. Only emit structured source URLs actually returned by search; distinguish insufficient evidence from infrastructure errors.

When adding tests, exercise public interfaces and fake only at the boundaries: use an HTTP transport fake for Brave and Pydantic AI's `TestModel` or `FunctionModel` with `Agent.override` for the model. Do not call live services from tests.
