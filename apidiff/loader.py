import json
from pathlib import Path

import yaml


class SpecError(Exception):
    pass


def load_spec(path):
    """Load an OpenAPI 3.x / Swagger 2 spec from a JSON or YAML file."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as e:
        raise SpecError(f"cannot read {path}: {e}")
    try:
        data = json.loads(text) if p.suffix.lower() == ".json" else yaml.safe_load(text)
    except (ValueError, yaml.YAMLError) as e:
        raise SpecError(f"cannot parse {path}: {e}")
    if not isinstance(data, dict) or not ("openapi" in data or "swagger" in data):
        raise SpecError(f"{path} is not an OpenAPI/Swagger document")
    return data


def resolve_ref(spec, ref):
    """Resolve a local '#/a/b/c' reference. Returns {} if unresolvable."""
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return {}
    node = spec
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            return {}
        node = node[part]
    return node if isinstance(node, dict) else {}
