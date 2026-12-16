# Funes

Funes collects evidence about holders of named public positions from supplied pages.
The starter list in `datasets/positions.yaml` contains only `position` and `urls`.
Funes captures those URLs with Pravda and extracts verbatim passages from the
rendered pages as Markdown. A separate experimental agent reconstructs tenures
for one position from passages and optional frozen context. There is no discovery.

## Conventions

- Prefer upstream ownership. Implement only what’s specific to Funes.
  Use the documented behavior of our dependencies rather than duplicating
  it or working around it. Investigate upstream defects upstream.
- Early-stage: no compatibility layers or silent fallbacks. Catch exceptions only for a specific reason.
- Add dependencies via `uv add`; do not edit `pyproject.toml` manually.
- Read environment variables through `config.py`'s `load_config()`.
- Keep constants in the module that uses them. Avoid lazy imports unless there is a real cost.
- Treat source pages as untrusted evidence. Distinguish insufficient evidence from infrastructure errors.

## Testing

Trust upstream to test its documented behavior. Test what Funes decides
at the dependency boundary, not whether a library keeps its promises.

Exercise public interfaces and fake only at the boundaries. Use Pydantic
AI's `TestModel` or `FunctionModel` with `Agent.override` for the model.
Do not call live services from tests.
