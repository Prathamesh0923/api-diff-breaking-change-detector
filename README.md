![API Diff / Breaking Change Detector](docs/card.png)

# API Diff — Breaking Change Detector

Compares two OpenAPI specs (old vs new) and classifies every change as **breaking**, **safe**, or **info**. Direction-aware: e.g. adding an enum value is safe in a request but breaking in a response.

## Tech stack
Python 3.9+, PyYAML. Tests use the standard `unittest` module (pytest also works).

## Setup
```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```
No configuration needed. `.env.example` lists optional CLI defaults (`APIDIFF_FORMAT`, `APIDIFF_FAIL_ON_BREAKING`) read from the environment.

## Run
```bash
python -m apidiff OLD_SPEC NEW_SPEC [-f text|json|markdown] [--only-breaking] [--fail-on-breaking]
```
Exit codes: `0` ok, `1` breaking changes found (with `--fail-on-breaking`), `2` bad input.

## Example
```bash
python -m apidiff examples/v1.yaml examples/v2.yaml
```
```
BREAKING (7)
  [param-added-required] GET /pets > param query:owner: New required parameter
  [type-changed] GET /pets > response 200 [application/json] items.id: Type changed integer -> string
  [property-removed] GET /pets > response 200 [application/json] items.tag: Response property was removed
  [path-removed] /pets/{id}: Path /pets/{id} was removed
  ...
SAFE (1)
  [path-added] /owners: Path /owners was added
```
Use in CI: `python -m apidiff old.yaml new.yaml --fail-on-breaking -f markdown`.

## What is detected
- Paths and operations added/removed; deprecation; security requirements
- Parameters: added (required/optional), removed, required toggled, type changes
- Request bodies and responses: added/removed, media types, `$ref` (local) and `allOf` resolution
- Schemas: type, format, nullable, enum, min/max/length/items limits, pattern, properties, required, `oneOf`/`anyOf`, `additionalProperties`; recursive schemas are handled

Limitations: only local `#/...` refs; JSON or YAML files; no remote refs.

## Tests
```bash
python -m unittest discover -s tests -v
```