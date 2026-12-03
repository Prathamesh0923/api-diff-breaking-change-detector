import json
from collections import Counter

from .model import Severity

ORDER = [Severity.BREAKING, Severity.INFO, Severity.SAFE]


def summary(changes):
    c = Counter(ch.severity for ch in changes)
    return {s.value: c.get(s, 0) for s in Severity}


def to_text(changes):
    lines = []
    for sev in ORDER:
        group = [c for c in changes if c.severity is sev]
        if not group:
            continue
        lines.append(f"{sev.value.upper()} ({len(group)})")
        lines += [f"  [{c.code}] {c.location}: {c.message}" for c in group]
        lines.append("")
    s = summary(changes)
    lines.append(f"Summary: {s['breaking']} breaking, {s['info']} info, {s['safe']} safe")
    return "\n".join(lines)


def to_json(changes):
    return json.dumps({"summary": summary(changes), "changes": [c.to_dict() for c in changes]}, indent=2)


def to_markdown(changes):
    s = summary(changes)
    out = ["# API Diff Report", "",
           f"**{s['breaking']} breaking**, {s['info']} info, {s['safe']} safe", ""]
    for sev in ORDER:
        group = [c for c in changes if c.severity is sev]
        if group:
            out += [f"## {sev.value.capitalize()}", "", "| Location | Code | Message |", "|---|---|---|"]
            out += [f"| `{c.location}` | {c.code} | {c.message} |" for c in group]
            out.append("")
    return "\n".join(out)


FORMATS = {"text": to_text, "json": to_json, "markdown": to_markdown}
