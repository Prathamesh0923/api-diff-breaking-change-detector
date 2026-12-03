from dataclasses import dataclass, asdict
from enum import Enum


class Severity(str, Enum):
    BREAKING = "breaking"
    SAFE = "safe"
    INFO = "info"


@dataclass(frozen=True)
class Change:
    severity: Severity
    code: str          # machine readable id, e.g. "param-added-required"
    location: str      # e.g. "GET /pets > param query:limit"
    message: str

    def to_dict(self):
        d = asdict(self)
        d["severity"] = self.severity.value
        return d
