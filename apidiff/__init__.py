"""API Diff: detect breaking changes between two OpenAPI specs."""
from .differ import diff_specs
from .model import Change, Severity
from .loader import load_spec

__all__ = ["diff_specs", "Change", "Severity", "load_spec"]
__version__ = "1.0.0"
