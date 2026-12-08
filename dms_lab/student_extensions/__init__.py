"""Student extension points (bonus A–E). Implement in your own module; keep the Protocol signatures.

Rules: read-only on labels (never mutate exports or normalized CSV in place), return Issue objects
with rule_ids prefixed ``X_`` (e.g. ``X_GEOM_CROSSING``), severity "review" unless you can prove
an error deterministically, and write tests with BOTH valid and invalid cases.
Register an extension with ``python -m dms_lab.student_extensions.run --module your_pkg.your_mod``.
"""
from .protocol import Extension, ExtensionContext  # noqa: F401
