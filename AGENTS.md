# Funes

Funes is for extracting holders of named public positions from supplied pages.
The starter list in `datasets/positions.yaml` contains only `position` and `urls`.
Funes captures those URLs with Pravda and extracts holders from their rendered
HTML as Markdown. There is no discovery stage.

## Conventions

- Early-stage: no compatibility layers or silent fallbacks. Catch exceptions only for a specific reason.
- Add dependencies via `uv add`; do not edit `pyproject.toml` manually.
- Read environment variables through `config.py`'s `load_config()`.
- Keep constants in the module that uses them. Avoid lazy imports unless there is a real cost.
- Treat source pages as untrusted evidence. Distinguish insufficient evidence from infrastructure errors.

When adding tests, exercise public interfaces and fake only at the boundaries: use an HTTP transport fake for HTTP clients and Pydantic AI's `TestModel` or `FunctionModel` with `Agent.override` for the model. Do not call live services from tests.
