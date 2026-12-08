"""Manifest contract (clips.csv, frame_map.csv, assignments.csv). No PII in these files."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

CLIPS_COLS = ["clip_id", "source_id", "source_uri", "license_id", "permission_ref", "subject_id", "session_id", "camera_id",
              "modality", "width", "height", "fps_num", "fps_den", "frame_count", "sha256", "scenario_tags",
              "source_start_pts", "source_end_pts", "guideline_version"]
FRAME_MAP_COLS = ["clip_id", "task_id", "task_frame", "source_frame", "pts_ms", "end_pts_ms", "image_name", "anchor", "is_duplicate"]
ASSIGN_COLS = ["group_id", "clip_id", "task_type", "task_id", "job_id", "annotator_id", "replica", "manifest_version"]
MODALITIES = {"rgb", "nir", "synthetic_rgb", "simulated_gray"}
PII_PATTERNS = [re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), re.compile(r"\b\d{9,12}\b")]


class ManifestError(Exception):
    pass


def read_csv(path: Path, cols: list[str]) -> list[dict]:
    if not path.exists():
        raise ManifestError(f"missing manifest {path}")
    with path.open(newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        missing = [c for c in cols if c not in (r.fieldnames or [])]
        if missing:
            raise ManifestError(f"{path.name}: missing columns {missing}")
        return [dict(row) for row in r]


def write_csv(path: Path, cols: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({c: ("" if row.get(c) is None else row.get(c)) for c in cols})


@dataclass
class Manifest:
    root: Path
    clips: dict[str, dict]
    frame_map: list[dict]
    assignments: list[dict]
    errors: list[str]

    def video_rows(self, clip_id: str) -> list[dict]:
        return sorted((r for r in self.frame_map if r["clip_id"] == clip_id and not r.get("image_name")),
                      key=lambda r: int(r["task_frame"]))

    def anchor_by_image(self) -> dict[str, dict]:
        return {r["image_name"]: r for r in self.frame_map if r.get("image_name")}

    def clip_for_task(self, task_id: int | None, task_name: str) -> str | None:
        """Task name first (create-tasks names tasks '<prefix>-state-<clip_id>[-rN]'): exports from several members'
        CVAT servers are merged, and task IDs from different servers collide. The task ID in frame_map is only a fallback."""
        base = re.sub(r"-r\d+$", "", task_name or "")
        for cid in sorted(self.clips, key=len, reverse=True):
            if base.endswith(f"-state-{cid}"):
                return cid
        if task_id is not None:
            ids = {r["clip_id"] for r in self.frame_map if r.get("task_id") and not r.get("image_name") and str(task_id) == r["task_id"]}
            if len(ids) == 1:
                return ids.pop()
        return None


def load_manifest(root: Path, *, require_assignments: bool = False) -> Manifest:
    root = Path(root)
    clips_rows = read_csv(root / "clips.csv", CLIPS_COLS)
    fmap = read_csv(root / "frame_map.csv", FRAME_MAP_COLS)
    assign = read_csv(root / "assignments.csv", ASSIGN_COLS) if (root / "assignments.csv").exists() else []
    if require_assignments and not assign:
        raise ManifestError("assignments.csv required")
    errors = validate(clips_rows, fmap)
    return Manifest(root, {r["clip_id"]: r for r in clips_rows}, fmap, assign, errors)


def validate(clips: list[dict], fmap: list[dict]) -> list[str]:
    errs = []
    seen = set()
    for r in clips:
        cid = r["clip_id"]
        if not cid or cid in seen:
            errs.append(f"clips.csv: empty or duplicate clip_id '{cid}'")
        seen.add(cid)
        if not r["permission_ref"].strip() or not r["license_id"].strip():
            errs.append(f"NO_PERMISSION: clip {cid} has no license_id/permission_ref")
        if r["modality"] not in MODALITIES:
            errs.append(f"clips.csv: clip {cid} modality '{r['modality']}' not in {sorted(MODALITIES)}")
        for k in ("width", "height", "fps_num", "fps_den", "frame_count"):
            if not str(r[k]).isdigit():
                errs.append(f"clips.csv: clip {cid} {k} not an integer")
        for k in ("source_uri", "subject_id", "session_id"):
            if any(p.search(r[k] or "") for p in PII_PATTERNS):
                errs.append(f"clips.csv: clip {cid} field {k} looks like PII")
    names = set()
    for r in fmap:
        if r["clip_id"] not in seen:
            errs.append(f"frame_map.csv: unknown clip_id {r['clip_id']}")
        if r.get("image_name"):
            if r["image_name"] in names:
                errs.append(f"frame_map.csv: duplicate image_name {r['image_name']}")
            names.add(r["image_name"])
    # video rows: task_frame contiguous 0..n-1 and count == frame_count
    for cid in seen:
        rows = sorted((r for r in fmap if r["clip_id"] == cid and not r.get("image_name")), key=lambda r: int(r["task_frame"]))
        if not rows:
            continue
        tf = [int(r["task_frame"]) for r in rows]
        if tf != list(range(len(tf))):
            errs.append(f"frame_map.csv: clip {cid} task_frame not contiguous from 0")
        fc = next((c["frame_count"] for c in clips if c["clip_id"] == cid), None)
        if fc and str(fc).isdigit() and int(fc) != len(rows):
            errs.append(f"frame_map.csv: clip {cid} has {len(rows)} rows, clips.csv frame_count={fc}")
    return errs
