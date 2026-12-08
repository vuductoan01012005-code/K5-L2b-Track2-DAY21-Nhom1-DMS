"""Shared output writer for `check` (used by CLI and demo)."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from .base_checks import RULES
from .report import summarize, write_html, write_issues_csv, write_json


def write_check_outputs(issues, ctx, out: Path, cfg, formats=("csv", "json", "html"), rules=None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    states = ctx.states
    units = {
        "clips": len({r["clip_id"] for r in states}),
        "state_frames": len(states),
        "state_frames_visible": sum(1 for r in states if r["visible_track"] == "1"),
        "state_frames_unknown_any": sum(1 for r in states if r["visible_track"] == "1" and any(
            r.get(f) == "unknown" for f in ("eye_left", "eye_right", "eye", "mouth", "head", "gaze"))),
        "events": len(ctx.events),
        "events_confirmed": sum(1 for e in ctx.events if e["status"] == "confirmed"),
        "events_pending": sum(1 for e in ctx.events if e["status"] == "pending"),
        "landmark_images": len({(r["clip_id"], r["source_frame"]) for r in ctx.landmarks}),
        "landmark_faces": len({(r["clip_id"], r["source_frame"], r["group_id"]) for r in ctx.faces}),
        "landmark_points": len(ctx.landmarks),
    }
    by_mod = Counter()
    by_scn = Counter()
    clips = ctx.report.get("clips", {})
    for i in issues:
        c = clips.get(i.clip_id, {})
        by_mod[c.get("modality", "n/a")] += 1
        for tag in (c.get("scenario_tags") or "n/a").split(";")[:1]:
            by_scn[tag] += 1
    meta = {"rules": sorted(rules) if rules else sorted(RULES), "guideline_version": ctx.report.get("guideline_version"),
            "annotation_version": ctx.version, "by_modality": dict(by_mod), "by_scenario": dict(by_scn),
            "by_annotator": "n/a (set annotator_id in assignments.csv)"}
    summary = summarize(issues, units=units, meta=meta)
    if "csv" in formats:
        write_issues_csv(out / "issues.csv", issues)
    write_json(out / "summary.json", summary)
    if "html" in formats:
        write_html(out / "report.html", issues, summary, "Day 21 DMS — QC report")
    return summary
