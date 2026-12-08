"""QC form (Phieu QC 3 mo rong) + Release/Hold/Rework decision rule (§7.2).

Denominators are kept per layer: frames, landmark points and events are NEVER summed together.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

QC_FORM_COLS = ["layer", "item_id", "clip_id", "sample_id", "result", "issue_id", "evidence", "reviewer", "reviewed_at", "version"]
QC_ITEMS = {
    "A1": "state values valid (enum, one state per group per frame)",
    "A2": "eye threshold open<20% / half 20-80% / closed>=80%",
    "A3": "glasses / mask handled (no guessing under occlusion)",
    "A4": "IR / modality recorded honestly (no gray-as-NIR)",
    "A5": "review flag + review_reason set where needed",
    "A6": "landmark group / 7 clusters / 50 IDs / visibility",
    "A7": "landmark position / geometry",
    "A8": "correct driver + data permission",
    "B1": "event range inside clip",
    "B2": "event duration threshold (16 / 30 frames @30fps)",
    "B3": "event boundaries (start true, end+1 false) within 3 frames",
    "B4": "missed / extra events",
    "B5": "overlap / save state",
    "B6": "unknown / partial / outside handling",
    "B7": "events consistent with export + version",
}


@dataclass
class Layer:
    name: str
    sample_n: int
    confirmed_errors: int
    critical_unresolved: int = 0
    systemic: bool = False

    @property
    def rate(self) -> float | None:
        return self.confirmed_errors / self.sample_n if self.sample_n else None


@dataclass
class QCInput:
    layers: list[Layer]
    permission_ok: bool = True
    reference_ok: bool = True      # gold/reference or adjudication available
    guideline_ok: bool = True
    coverage_ok: bool = True
    review_complete: bool = True
    release_max: float = 0.05
    partial_max: float = 0.10
    notes: list[str] = field(default_factory=list)


def decide(q: QCInput) -> dict:
    """Priority: Hold > Rework (batch) > Rework (partial) > Release."""
    reasons = []
    if not q.permission_ok:
        reasons.append("data permission missing or unclear")
    if not q.reference_ok:
        reasons.append("no adjudicated reference / gold for the sample")
    if not q.guideline_ok:
        reasons.append("guideline version unclear")
    if any(l.critical_unresolved for l in q.layers):
        reasons.append("critical issue not yet adjudicated")
    if any(l.sample_n == 0 for l in q.layers):
        reasons.append("a layer has no checked sample (cannot compute rate)")
    if reasons:
        return {"decision": "Hold", "reasons": reasons, "rates": _rates(q)}
    rates = _rates(q)
    if any(l.systemic for l in q.layers):
        return {"decision": "Rework (batch)", "reasons": ["systemic error found: " + ", ".join(l.name for l in q.layers if l.systemic)], "rates": rates}
    over = [l.name for l in q.layers if l.rate > q.partial_max]
    if over:
        return {"decision": "Rework (batch)", "reasons": [f"error rate > {q.partial_max:.0%} in layer(s) {over}"], "rates": rates}
    mid = [l.name for l in q.layers if q.release_max < l.rate <= q.partial_max]
    if mid:
        return {"decision": "Rework (partial)", "reasons": [f"error rate in ({q.release_max:.0%}, {q.partial_max:.0%}] for {mid}"], "rates": rates}
    if not q.coverage_ok or not q.review_complete:
        return {"decision": "Hold", "reasons": ["coverage insufficient or review not complete"], "rates": rates}
    return {"decision": "Release", "reasons": [f"every layer <= {q.release_max:.0%}, no unresolved critical/systemic issue, review complete"], "rates": rates,
            "caveat": "Decision on the checked sample only; not a product/Euro NCAP claim."}


def _rates(q: QCInput) -> dict:
    return {l.name: {"n": l.sample_n, "confirmed_errors": l.confirmed_errors, "rate": l.rate} for l in q.layers}


def write_qc_form_template(path: Path, clip_ids: list[str], version: str, stills: set[str] | frozenset = frozenset()) -> None:
    """One row per (clip, QC item). Still-image clips (landmark images only) get the landmark/driver items A6-A8 only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=QC_FORM_COLS)
        w.writeheader()
        for clip in clip_ids:
            for item in QC_ITEMS:
                if clip in stills and item not in ("A6", "A7", "A8"):
                    continue
                w.writerow({"layer": "A" if item.startswith("A") else "B", "item_id": item, "clip_id": clip, "sample_id": "",
                            "result": "", "issue_id": "", "evidence": "", "reviewer": "", "reviewed_at": "", "version": version})
