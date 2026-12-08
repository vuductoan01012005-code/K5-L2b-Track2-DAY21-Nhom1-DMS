"""Interfaces for bonus checkers. No algorithm is provided here on purpose."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from ..config import LabConfig
from ..report import Issue


@dataclass
class ExtensionContext:
    work_dir: Path            # normalized folder (states.csv, landmarks.csv, faces.csv, events.csv, unknown.csv)
    cfg: LabConfig            # schema: cfg.skeletons, cfg.skeleton_raw["ear"], cfg.skeleton_raw["mirror_pairs"], cfg.taxonomy
    states: list[dict]
    landmarks: list[dict]
    faces: list[dict]
    events: list[dict]


@runtime_checkable
class Extension(Protocol):
    """A read-only checker. ``name`` is shown in reports; ``rule_ids`` lists the X_* rules it can emit."""

    name: str
    rule_ids: tuple[str, ...]

    def run(self, ctx: ExtensionContext) -> list[Issue]:
        ...


# ---------------------------------------------------------------------------------------------
# Option A — Geometry (stub): detect PROPER crossings of non-adjacent edges inside a closed cluster.
#   Must NOT flag touching endpoints / collinear overlap of a closed eye or closed lips (T06), must
#   flag swapped IDs that create a crossing (T07) and inner lip outside outer lip (T08).
# Option B — Temporal (stub): run-length / window rules on states.csv (jumps, broken events, drift).
# Option C — Eye signal (stub): EAR per slide mapping (cfg.skeleton_raw["ear"]) and a PERCLOS proxy
#   with invalid denominators -> None, coverage < 80% -> "insufficient" (T18, T19).
# Option D — CVAT extension: sidecar review queue (HTML/FastAPI) that opens job/frame URLs.
# Option E — AI assist: local model proposals compared with manual labels on the same subset.
# ---------------------------------------------------------------------------------------------
