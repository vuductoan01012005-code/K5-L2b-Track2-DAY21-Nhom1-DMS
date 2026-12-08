"""normalize: CVAT exports + manifest + schema -> states/landmarks/faces/events/unknown CSV + report.

Never modifies raw exports. Fails closed (exit != 0 + issue) when an export cannot be mapped to a clip/frame.
"""
from __future__ import annotations

import csv
import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from . import __version__
from .config import LabConfig
from .cvat_adapter import ExportError, ParsedExport, load_exports
from .events import event_rows_from_attr, runs
from .manifests import Manifest, load_manifest
from .report import Issue, write_json
from .schema import event_defs, state_fields
from .timeutil import fmt_ms, pts_ms

STATE_COLS_BASE = ["clip_id", "driver_id", "task_frame", "source_frame", "pts_ms", "end_pts_ms", "visible_track", "obs", "explicit"]
EVENT_COLS = ["clip_id", "driver_id", "event", "start", "end", "start_pts_ms", "end_pts_ms", "duration_s", "n_frames",
              "partial_start", "partial_end", "status", "source_export_sha256", "guideline_version"]
UNKNOWN_COLS = ["clip_id", "driver_id", "field", "start", "end", "reason"]
LANDMARK_COLS = ["clip_id", "source_frame", "face_uid", "role", "group_id", "skeleton", "point_id", "x", "y", "visibility",
                 "visibility_reason", "source_object_id", "image_name", "task_id", "width", "height"]
FACE_COLS = ["clip_id", "source_frame", "image_name", "face_uid", "role", "group_id", "x1", "y1", "x2", "y2", "width",
             "height", "n_boxes", "task_id", "source_object_id"]
POINT_RE = re.compile(r"^p(\d+)$")


class NormalizeError(Exception):
    pass


@dataclass
class NormResult:
    states: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    unknown: list[dict] = field(default_factory=list)
    landmarks: list[dict] = field(default_factory=list)
    faces: list[dict] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    report: dict = field(default_factory=dict)

    @property
    def blocked(self) -> bool:
        return any(i.severity == "blocker" for i in self.issues)


def file_sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).exists() else ""


def _track_fields(cfg: LabConfig) -> list[str]:
    return list(state_fields(cfg)) + ["can_review"] + [d["attribute"] for d in event_defs(cfg).values()]


def state_cols(cfg: LabConfig) -> list[str]:
    return STATE_COLS_BASE + _track_fields(cfg)


# --------------------------------------------------------------------------- video
def _expand_track(tr, lo: int, hi: int) -> dict[int, tuple[str, dict | None, bool]]:
    """frame -> (obs, attrs|None, explicit). Dense CVAT exports: a gap inside an active track = deleted frame."""
    boxes = tr.boxes
    dense = any(not b.keyframe for b in boxes)
    by_frame = {b.frame: b for b in boxes}
    out: dict[int, tuple[str, dict | None, bool]] = {}
    prev = None
    nxt_idx = 0
    frames_sorted = [b.frame for b in boxes]
    for f in range(lo, hi + 1):
        b = by_frame.get(f)
        if b is not None:
            prev = b
            out[f] = ("outside", None, b.keyframe) if b.outside else ("observed", dict(b.attrs), b.keyframe)
            continue
        if prev is None:
            out[f] = ("no_track", None, False)
            continue
        if prev.outside:
            out[f] = ("outside", None, False)
            continue
        later = [x for x in frames_sorted if x > f]
        if dense:
            out[f] = ("deleted", None, False) if later else ("no_track", None, False)
        else:
            out[f] = ("observed", dict(prev.attrs), False)   # inherited from previous keyframe within active range
    return out


def _map_video(pe: ParsedExport, man: Manifest, cfg: LabConfig, issues: list[Issue]) -> str | None:
    clip = None
    if pe.job_id is not None:
        ids = {a["clip_id"] for a in man.assignments if a.get("job_id") and str(pe.job_id) == a["job_id"]}
        clip = ids.pop() if len(ids) == 1 else None
    if clip is None:
        clip = man.clip_for_task(pe.task_id, pe.task_name)
    if clip is None:
        issues.append(Issue("BAD_FRAME_MAP", "blocker", evidence_ref=pe.source, observed=f"task_id={pe.task_id} job_id={pe.job_id} name='{pe.task_name}'",
                            expected="task/job listed in frame_map.csv or assignments.csv, or task name '<prefix>-state-<clip_id>'"))
    return clip


def normalize_video(pes: list[ParsedExport], man: Manifest, cfg: LabConfig, res: NormResult) -> None:
    fields = _track_fields(cfg)
    per_clip: dict[str, list[ParsedExport]] = {}
    for pe in pes:
        clip = _map_video(pe, man, cfg, res.issues)
        if clip:
            per_clip.setdefault(clip, []).append(pe)
    fps_num, fps_den = cfg.fps_num, cfg.fps_den
    for clip, exports in sorted(per_clip.items()):
        rows_map = man.video_rows(clip)
        cinfo = man.clips[clip]
        n = len(rows_map)
        if n == 0:
            res.issues.append(Issue("BAD_FRAME_MAP", "blocker", clip_id=clip, observed="no video rows in frame_map.csv", expected="one row per task frame"))
            continue
        if (int(cinfo["fps_num"]), int(cinfo["fps_den"])) != (fps_num, fps_den):
            res.issues.append(Issue("BAD_FRAME_MAP", "blocker", clip_id=clip, observed=f"fps {cinfo['fps_num']}/{cinfo['fps_den']}",
                                    expected=f"CFR {fps_num}/{fps_den} (baseline adapter); VFR/step!=1 needs an advanced adapter"))
            continue
        frames: dict[int, tuple[str, dict | None, bool]] = {}
        driver_ids: set[str] = set()
        shas = []
        ok = True
        for pe in exports:
            shas.append(pe.sha256)
            if pe.frame_filter not in ("", "step=1"):
                res.issues.append(Issue("BAD_FRAME_MAP", "blocker", clip_id=clip, evidence_ref=pe.source, observed=f"frame_filter={pe.frame_filter}", expected="step=1"))
                ok = False
            if pe.job_id is None and pe.size != n:
                res.issues.append(Issue("BAD_FRAME_MAP", "blocker", clip_id=clip, evidence_ref=pe.source, observed=f"task size {pe.size}", expected=f"{n} frames (frame_map)"))
                ok = False
            if pe.data_start_frame not in (None, 0):
                res.issues.append(Issue("BAD_FRAME_MAP", "blocker", clip_id=clip, evidence_ref=pe.source,
                                        observed=f"task data start_frame={pe.data_start_frame}",
                                        expected="task created from the whole prepared clip (start_frame=0) so task_frame maps via frame_map.csv"))
                ok = False
            if pe.stop_frame >= n or pe.start_frame < 0:
                res.issues.append(Issue("BAD_FRAME_MAP", "blocker", clip_id=clip, evidence_ref=pe.source, observed=f"frames {pe.start_frame}..{pe.stop_frame}", expected=f"0..{n - 1}"))
                ok = False
            if not ok:
                continue
            drivers = [t for t in pe.tracks if t.label == cfg.taxonomy["state_label"] and
                       (t.boxes and t.boxes[0].attrs.get("role", "driver") == "driver")]
            if not drivers:
                res.issues.append(Issue("MISSING_DRIVER", "blocker", clip_id=clip, evidence_ref=pe.source,
                                        observed="no face_state track with role=driver", expected="exactly one driver track"))
                continue
            expanded = [(_expand_track(t, pe.start_frame, pe.stop_frame), t) for t in drivers]
            if len(drivers) > 1:
                both = [f for f in range(pe.start_frame, pe.stop_frame + 1)
                        if sum(1 for e, _ in expanded if e[f][0] == "observed") > 1]
                for s, e in runs([f in set(both) for f in range(n)], bool):
                    res.issues.append(Issue("MULTIPLE_DRIVER", "error", clip_id=clip, source_frame_start=s, source_frame_end=e,
                                            evidence_ref=pe.source, observed=f"{len(drivers)} driver tracks visible", expected="one driver track per frame"))
            for f in range(pe.start_frame, pe.stop_frame + 1):
                cands = [e[f] for e, _ in expanded if e[f][0] == "observed"]
                val = cands[0] if cands else next((e[f] for e, _ in expanded if e[f][0] in ("outside", "deleted")), expanded[0][0][f])
                if f in frames and frames[f][0] == "observed" and val[0] == "observed":
                    if {k: frames[f][1].get(k) for k in fields} != {k: val[1].get(k) for k in fields}:
                        res.issues.append(Issue("EXPORT_CONFLICT", "error", clip_id=clip, source_frame_start=f, source_frame_end=f,
                                                evidence_ref=pe.source, observed="overlapping job exports disagree", expected="identical labels in overlap"))
                    continue
                if f not in frames or frames[f][0] != "observed":
                    frames[f] = val
            for t in drivers:
                for b in t.boxes:
                    if b.attrs.get("driver_id"):
                        driver_ids.add(b.attrs["driver_id"])
                        break
        if not frames:
            continue
        if not driver_ids:
            res.issues.append(Issue("MISSING_DRIVER", "error", clip_id=clip, field="driver_id", observed="empty driver_id", expected="pseudonymous driver_id"))
        driver_id = sorted(driver_ids)[0] if driver_ids else ""
        missing = [f for f in range(n) if f not in frames]
        for s, e in runs([f in set(missing) for f in range(n)], bool):
            res.issues.append(Issue("EXPORT_COVERAGE", "blocker", clip_id=clip, source_frame_start=int(rows_map[s]["source_frame"]),
                                    source_frame_end=int(rows_map[e]["source_frame"]), observed=f"task frames {s}..{e} not in any export",
                                    expected="export covering every task frame (task export or all jobs)"))
        deleted = [f for f, v in frames.items() if v[0] == "deleted"]
        for s, e in runs([f in set(deleted) for f in range(n)], bool):
            res.issues.append(Issue("DELETED_FRAME", "review", clip_id=clip, source_frame_start=int(rows_map[s]["source_frame"]),
                                    source_frame_end=int(rows_map[e]["source_frame"]), observed="frame deleted/absent inside active track",
                                    expected="states unknown (not forward-filled); confirm frame deletion is intended"))
        per_frame_attrs: list[dict | None] = []
        for f in range(n):
            obs, attrs, explicit = frames.get(f, ("not_exported", None, False))
            r = rows_map[f]
            row = {"clip_id": clip, "driver_id": driver_id, "task_frame": f, "source_frame": int(r["source_frame"]),
                   "pts_ms": r["pts_ms"], "end_pts_ms": r["end_pts_ms"], "visible_track": int(obs == "observed"), "obs": obs,
                   "explicit": int(bool(explicit))}
            for k in fields:
                if obs == "observed":
                    v = attrs.get(k)
                    row[k] = v if v is not None else "__missing__"
                else:
                    row[k] = "unknown" if k != "can_review" else "false"
                    if k == "review_reason":
                        row[k] = "none"
            res.states.append(row)
            per_frame_attrs.append(row if obs == "observed" else None)
        sha = ",".join(sorted(set(shas)))
        for name, d in event_defs(cfg).items():
            vals = [r[d["attribute"]] if r else None for r in per_frame_attrs]
            for ev in event_rows_from_attr(vals, clip_id=clip, driver_id=driver_id, event=name, rule=d["rule"], fps_num=fps_num, fps_den=fps_den):
                res.events.append({
                    "clip_id": clip, "driver_id": driver_id, "event": name,
                    "start": int(rows_map[ev.start]["source_frame"]), "end": int(rows_map[ev.end]["source_frame"]),
                    "start_pts_ms": fmt_ms(ev.start_pts_ms), "end_pts_ms": fmt_ms(ev.end_pts_ms),
                    "duration_s": f"{float(ev.duration_s):.6f}", "n_frames": ev.n,
                    "partial_start": int(ev.partial_start), "partial_end": int(ev.partial_end), "status": ev.status,
                    "source_export_sha256": sha, "guideline_version": cfg.guideline_version})
        # unknown intervals
        for k in list(state_fields(cfg)) + [d["attribute"] for d in event_defs(cfg).values()]:
            if k == "review_reason":
                continue
            for s, e in runs(per_frame_attrs, lambda r: r is not None and r.get(k) == "unknown"):
                reasons = Counter(per_frame_attrs[i]["review_reason"] for i in range(s, e + 1))
                reason = reasons.most_common(1)[0][0]
                res.unknown.append({"clip_id": clip, "driver_id": driver_id, "field": k, "start": int(rows_map[s]["source_frame"]),
                                    "end": int(rows_map[e]["source_frame"]), "reason": reason if reason != "none" else "no_reason"})
        obs_list = [frames.get(f, ("not_exported",))[0] for f in range(n)]
        for kind in ("outside", "deleted", "no_track", "not_exported"):
            for s, e in runs(obs_list, lambda o: o == kind):
                res.unknown.append({"clip_id": clip, "driver_id": driver_id, "field": "track", "start": int(rows_map[s]["source_frame"]),
                                    "end": int(rows_map[e]["source_frame"]), "reason": kind})
        res.report.setdefault("clips", {})[clip] = {
            "frames": n, "observed": sum(1 for o in obs_list if o == "observed"), "exports": [p.source for p in exports],
            "task_id": next((p.task_id for p in exports if p.task_id), None),
            "segments": sorted({s for p in exports for s in p.segments}), "driver_id": driver_id,
            "modality": man.clips[clip]["modality"], "scenario_tags": man.clips[clip]["scenario_tags"]}


def _not_exported(man: Manifest, res: NormResult, imgs: list) -> dict:
    """Manifest clips/images with no export in the input folder. Not an issue: one member's own exports cover only their
    clip. The person who merges the group's exports must see both lists empty (overlap folder: only the -r2 clip)."""
    seen_imgs = {Path(im.name).name for pe in imgs for im in pe.images}
    video = [c for c in man.clips if not man.clips[c]["source_uri"].startswith("stills:")]
    return {"clips": [c for c in video if c not in res.report.get("clips", {})],
            "images": sorted(r["image_name"] for r in man.frame_map if r.get("image_name") and r["image_name"] not in seen_imgs)}


# --------------------------------------------------------------------------- images
def normalize_images(pes: list[ParsedExport], man: Manifest, cfg: LabConfig, res: NormResult) -> None:
    anchors = man.anchor_by_image()
    for pe in pes:
        res.report.setdefault("image_tasks", []).append({"source": pe.source, "task_id": pe.task_id, "job_id": pe.job_id,
                                                         "segments": pe.segments, "images": len(pe.images)})
        for im in pe.images:
            a = anchors.get(im.name) or anchors.get(Path(im.name).name)
            if a is None:
                res.issues.append(Issue("BAD_FRAME_MAP", "blocker", evidence_ref=f"{pe.source}:{im.name}", observed=f"image '{im.name}' not in frame_map.csv",
                                        expected="every landmark image listed with clip_id/source_frame"))
                continue
            clip, sf = a["clip_id"], int(a["source_frame"])
            groups: dict[int, list] = {}
            for sh in im.shapes:
                groups.setdefault(sh.group_id, []).append(sh)
            for gid, shapes in sorted(groups.items()):
                boxes = [s for s in shapes if s.kind == "box" and s.label == cfg.taxonomy["face_label"]]
                sks = [s for s in shapes if s.kind == "skeleton"]
                face_uid = boxes[0].attrs.get("face_uid", "") if boxes else ""
                role = boxes[0].attrs.get("role", "") if boxes else ""
                if gid != 0 and not face_uid:
                    face_uid = f"{im.name}#g{gid}"
                if gid == 0:
                    face_uid = ""
                for b in boxes:
                    res.faces.append({"clip_id": clip, "source_frame": sf, "image_name": im.name, "face_uid": face_uid,
                                      "role": b.attrs.get("role", ""), "group_id": gid, "x1": b.xyxy[0], "y1": b.xyxy[1],
                                      "x2": b.xyxy[2], "y2": b.xyxy[3], "width": im.width, "height": im.height,
                                      "n_boxes": len(boxes), "task_id": pe.task_id or "", "source_object_id": f"{im.id}:{b.index}"})
                for sk in sks:
                    reason = sk.attrs.get("visibility_reason", "none") or "none"
                    for p in sk.points:
                        m = POINT_RE.match(p.label or "")
                        pid = int(m.group(1)) if m else ""
                        if p.outside:
                            vis, x, y = "outside", None, None
                        else:
                            vis = "occluded" if p.occluded else "visible"
                            x, y = p.x, p.y
                        res.landmarks.append({
                            "clip_id": clip, "source_frame": sf, "face_uid": face_uid, "role": role, "group_id": gid,
                            "skeleton": sk.label, "point_id": pid, "x": "" if x is None else repr(float(x)),
                            "y": "" if y is None else repr(float(y)), "visibility": vis,
                            "visibility_reason": "none" if vis == "visible" else reason,
                            "source_object_id": f"{im.id}:{sk.index}", "image_name": im.name, "task_id": pe.task_id or "",
                            "width": im.width, "height": im.height})


# --------------------------------------------------------------------------- driver
def _write(path: Path, cols: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in cols})


def run_normalize(inp: Path, out: Path, cfg: LabConfig, manifest_dir: Path | None = None) -> NormResult:
    res = NormResult()
    manifest_dir = Path(manifest_dir) if manifest_dir else cfg.resolve(cfg.get("paths.manifests"))
    man = load_manifest(manifest_dir)
    for err in man.errors:
        rule = "NO_PERMISSION" if err.startswith("NO_PERMISSION") else "BAD_FRAME_MAP"
        res.issues.append(Issue(rule, "blocker", observed=err, expected="valid manifest", evidence_ref="manifest"))
    try:
        pes = load_exports(inp)
    except ExportError as e:
        raise NormalizeError(str(e))
    if not pes:
        raise NormalizeError(f"no CVAT XML/zip exports found in {inp}")
    vids = [p for p in pes if p.kind == "video"]
    imgs = [p for p in pes if p.kind == "images"]
    normalize_video(vids, man, cfg, res)
    normalize_images(imgs, man, cfg, res)
    for pe in pes:
        for w in pe.warnings:
            res.issues.append(Issue("ADAPTER_WARNING", "review", evidence_ref=pe.source, observed=w))
    tax_p, sk_p = cfg.resolve(cfg.raw["taxonomy"]), cfg.resolve(cfg.raw["skeleton"])
    res.report.update({
        "tool": f"dms_lab {__version__}", "guideline_version": cfg.guideline_version,
        "config": str(cfg.path), "schema_sha256": {"taxonomy": file_sha(tax_p), "skeleton": file_sha(sk_p)},
        "manifest_dir": str(manifest_dir),
        "manifest_sha256": {n: file_sha(manifest_dir / n) for n in ("clips.csv", "frame_map.csv", "assignments.csv")},
        "inputs": [{"source": p.source, "sha256": p.sha256, "kind": p.kind, "task_id": p.task_id, "job_id": p.job_id,
                    "task_name": p.task_name, "frames": [p.start_frame, p.stop_frame]} for p in pes],
        "counts": {"states": len(res.states), "events": len(res.events), "unknown": len(res.unknown),
                   "landmarks": len(res.landmarks), "faces": len(res.faces)},
        "issues": [i.row() for i in res.issues],
        "blocked": res.blocked,
        "raw_exports_modified": False,
        "not_exported": _not_exported(man, res, imgs),
    })
    out.mkdir(parents=True, exist_ok=True)
    _write(out / "states.csv", state_cols(cfg), res.states)
    _write(out / "events.csv", EVENT_COLS, res.events)
    _write(out / "unknown.csv", UNKNOWN_COLS, res.unknown)
    _write(out / "landmarks.csv", LANDMARK_COLS, res.landmarks)
    _write(out / "faces.csv", FACE_COLS, res.faces)
    write_json(out / "normalization_report.json", res.report)
    return res
