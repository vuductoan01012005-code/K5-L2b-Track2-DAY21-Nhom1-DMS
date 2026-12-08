"""Baseline QC rules (instructor-provided, deterministic, read-only).

Flags are *review requests*. A flag is not a confirmed label error until a reviewer decides.
Severity: blocker (cannot trust the dataset/pipeline), error (rule violation), review (needs a human look).
"""
from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from .config import LabConfig
from .cvat_api import job_url, load_credentials
from .events import UNOBSERVABLE, evidence_runs, runs
from .manifests import load_manifest
from .report import Issue, dedupe
from .schema import STATE_GROUPS, aggregate_eye, event_defs, state_fields
from .timeutil import meets_threshold

RULES = {
    # structure / landmark
    "SCHEMA_ENUM": "error", "MISSING_FIELD": "error", "DUPLICATE_POINT_ID": "error", "MISSING_POINT_ID": "error",
    "INVALID_COORD": "error", "BAD_GROUP": "error", "OUT_OF_FRAME_VISIBLE": "error", "BAD_FRAME_MAP": "blocker",
    "MISSING_DRIVER": "error", "NO_PERMISSION": "blocker", "OUTSIDE_REASON": "review", "VISIBILITY_MIN": "review",
    # temporal
    "EVENT_RANGE": "blocker", "EVENT_DURATION": "error", "EVENT_OVERLAP": "error", "EVENT_UNKNOWN": "review",
    "EVENT_STATE_CONFLICT": "error", "EYE_AGGREGATE_MISMATCH": "error", "UNKNOWN_NO_REASON": "review",
    "REVIEW_FLAG": "review", "MULTIPLE_DRIVER": "error",
    # normalization
    "EXPORT_COVERAGE": "blocker", "EXPORT_CONFLICT": "error", "DELETED_FRAME": "review", "ADAPTER_WARNING": "review",
}


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _num(s: str) -> float | None:
    if s is None or s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return float("nan")


class Ctx:
    def __init__(self, work: Path, cfg: LabConfig):
        self.cfg = cfg
        self.work = work
        self.states = _read(work / "states.csv")
        self.events = _read(work / "events.csv")
        self.unknown = _read(work / "unknown.csv")
        self.landmarks = _read(work / "landmarks.csv")
        self.faces = _read(work / "faces.csv")
        rp = work / "normalization_report.json"
        self.report = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {}
        self.host = (load_credentials().get("CVAT_HOST") or "").rstrip("/")
        self.version = ",".join(sorted({i.get("sha256", "")[:12] for i in self.report.get("inputs", [])}))
        md = self.report.get("manifest_dir")
        self.manifest = None
        if md and Path(md).exists():
            try:
                self.manifest = load_manifest(Path(md))
            except Exception:
                self.manifest = None

    def video_url(self, clip: str, frame: int | str) -> tuple[str, str]:
        c = self.report.get("clips", {}).get(clip)
        if not c or not c.get("task_id") or frame == "":
            return "", ""
        for jid, s, e in c.get("segments", []):
            if s <= int(frame) <= e:
                return str(jid), job_url(self.host, c["task_id"], jid, int(frame)) if self.host else ""
        return "", ""

    def image_url(self, image_name: str) -> tuple[str, str]:
        """Job/frame link for a landmark image, from the export itself (task id + image index), not from manifests."""
        if not hasattr(self, "_img_index"):
            self._img_index = {}
            for r in self.landmarks + self.faces:
                if r.get("task_id") and r.get("source_object_id"):
                    self._img_index.setdefault(r["image_name"], (int(r["task_id"]), int(r["source_object_id"].split(":")[0])))
        hit = self._img_index.get(image_name)
        if not hit:
            return "", ""
        tid, frame = hit
        for t in self.report.get("image_tasks", []):
            if t.get("task_id") == tid:
                for jid, s, e in t.get("segments", []):
                    if s <= frame <= e:
                        return str(jid), job_url(self.host, tid, jid, frame) if self.host else ""
        return "", ""


def _intervals(ctx: Ctx, rows_by_clip: dict[str, list[dict]], pred, mk) -> list[Issue]:
    out = []
    for clip, rows in rows_by_clip.items():
        for s, e in runs(rows, pred):
            out.append(mk(clip, rows, s, e))
    return out


def check_states(ctx: Ctx) -> list[Issue]:
    cfg = ctx.cfg
    sf = state_fields(cfg)
    evd = event_defs(cfg)
    ev_fields = {d["attribute"]: cfg.taxonomy["event_fields"][d["attribute"]] for d in evd.values()}
    by_clip: dict[str, list[dict]] = defaultdict(list)
    for r in ctx.states:
        by_clip[r["clip_id"]].append(r)
    for rows in by_clip.values():
        rows.sort(key=lambda r: int(r["task_frame"]))
    issues: list[Issue] = []

    def mk(rule, field, observed, expected, sev=None):
        def _m(clip, rows, s, e):
            jid, url = ctx.video_url(clip, rows[s]["task_frame"])
            return Issue(rule, sev or RULES[rule], clip_id=clip, source_frame_start=int(rows[s]["source_frame"]),
                         source_frame_end=int(rows[e]["source_frame"]), field=field,
                         observed=observed(rows, s, e) if callable(observed) else observed, expected=expected,
                         evidence_ref=f"states.csv task_frame {rows[s]['task_frame']}..{rows[e]['task_frame']}",
                         job_id=jid, review_url=url, annotation_version=ctx.version)
        return _m

    vis = lambda r: r["visible_track"] == "1"
    all_enum = {**sf, **ev_fields, "can_review": ["true", "false"]}
    for f, allowed in all_enum.items():
        issues += _intervals(ctx, by_clip, lambda r, f=f: vis(r) and r.get(f) == "__missing__",
                             mk("MISSING_FIELD", f, "attribute missing in export", "attribute present on every keyframe"))
        issues += _intervals(ctx, by_clip, lambda r, f=f, a=allowed: vis(r) and r.get(f) not in a and r.get(f) != "__missing__",
                             mk("SCHEMA_ENUM", f, lambda rows, s, e, f=f: f"value '{rows[s].get(f)}'", f"one of {allowed}"))
    # eye aggregate
    def agg_bad(r):
        if not vis(r) or any(r.get(k) not in sf[k] for k in ("eye_left", "eye_right", "eye")):
            return False
        return aggregate_eye(r["eye_left"], r["eye_right"])[0] != r["eye"]
    issues += _intervals(ctx, by_clip, agg_bad, mk(
        "EYE_AGGREGATE_MISMATCH", "eye",
        lambda rows, s, e: f"eye={rows[s]['eye']} (left={rows[s]['eye_left']}, right={rows[s]['eye_right']})",
        "eye = aggregate(eye_left, eye_right) per guideline §4.1"))
    # unknown without reason
    for f in list(STATE_GROUPS) + list(ev_fields):
        issues += _intervals(ctx, by_clip, lambda r, f=f: vis(r) and r.get(f) == "unknown" and r.get("review_reason") == "none",
                             mk("UNKNOWN_NO_REASON", f, "unknown with review_reason=none", "set review_reason (occlusion/blur/...) or a definite value"))
    issues += _intervals(ctx, by_clip, lambda r: vis(r) and r.get("review_reason") not in ("none", "", None) and r.get("can_review") == "false",
                         mk("REVIEW_FLAG", "can_review", lambda rows, s, e: f"review_reason={rows[s]['review_reason']} but can_review=false",
                            "can_review=true when a review_reason is set (lab v1.1 interpretation)"))
    # event vs evidence
    fps_num, fps_den = cfg.fps_num, cfg.fps_den
    for clip, rows in by_clip.items():
        n = len(rows)
        st = [r if vis(r) else None for r in rows]
        for name, d in evd.items():
            attr, ef, ev = d["attribute"], d["evidence"]["field"], d["evidence"]["value"]
            # (a) event true but evidence differs
            issues += [mk("EVENT_STATE_CONFLICT", attr, f"{attr}=true but {ef}!={ev}", f"{attr}=true only where {ef}={ev}")(clip, rows, s, e)
                       for s, e in runs(st, lambda r: r is not None and r.get(attr) == "true" and r.get(ef) != ev and r.get(ef) not in UNOBSERVABLE)]
            issues += [mk("EVENT_UNKNOWN", attr, f"{attr}=true but {ef} unobservable", "insufficient evidence: reviewer decides; do not auto-confirm")(clip, rows, s, e)
                       for s, e in runs(st, lambda r: r is not None and r.get(attr) == "true" and r.get(ef) in UNOBSERVABLE)]
            # (b) evidence run long enough (or partial) but event not true
            for s, e in evidence_runs(st, ef, ev):
                partial = s == 0 or e == n - 1
                if not (meets_threshold(d["rule"], e - s + 1, fps_num, fps_den) or partial):
                    continue
                for s2, e2 in runs(st[s:e + 1], lambda r: r.get(attr) == "false"):
                    issues.append(mk("EVENT_STATE_CONFLICT", attr,
                                     f"{ef}={ev} for {e - s + 1} frames ({rows[s]['source_frame']}..{rows[e]['source_frame']}) but {attr}=false",
                                     f"{attr}=true across the qualifying {ef}={ev} run (rule {d['rule']})")(clip, rows, s + s2, s + e2))
            # (c) event unknown while evidence observable
            issues += [mk("EVENT_UNKNOWN", attr, f"{attr}=unknown while {ef} is observable", "definite true/false when evidence is observable")(clip, rows, s, e)
                       for s, e in runs(st, lambda r: r is not None and r.get(attr) == "unknown" and r.get(ef) not in UNOBSERVABLE)]
    return issues


def check_events(ctx: Ctx) -> list[Issue]:
    issues: list[Issue] = []
    frames_per_clip = Counter(r["clip_id"] for r in ctx.states)
    vis_frames: dict[str, set[int]] = defaultdict(set)
    for r in ctx.states:
        if r["visible_track"] == "1":
            vis_frames[r["clip_id"]].add(int(r["source_frame"]))
    src_range = defaultdict(lambda: [math.inf, -math.inf])
    for r in ctx.states:
        sr = src_range[r["clip_id"]]
        sr[0], sr[1] = min(sr[0], int(r["source_frame"])), max(sr[1], int(r["source_frame"]))
    evd = event_defs(ctx.cfg)
    for ev in ctx.events:
        clip, s, e = ev["clip_id"], int(ev["start"]), int(ev["end"])
        jid, url = ctx.video_url(clip, s - int(src_range[clip][0]) if clip in src_range else "")
        base = dict(clip_id=clip, source_frame_start=s, source_frame_end=e, field=ev["event"], job_id=jid, review_url=url,
                    evidence_ref=f"events.csv {ev['event']} {s}..{e}", annotation_version=ctx.version)
        lo, hi = src_range.get(clip, [math.inf, -math.inf])
        if e < s or s < lo or e > hi or not all(f in vis_frames[clip] for f in range(s, e + 1)):
            issues.append(Issue("EVENT_RANGE", "blocker", observed=f"interval {s}..{e}", expected=f"inside clip {lo}..{hi} and only on visible frames", **base))
            continue
        n = e - s + 1
        rule = evd[ev["event"]]["rule"]
        thr = "> 0.5 s (>=16 frames @30fps)" if rule == "gt_half_s" else ">= 1 s (>=30 frames @30fps)"
        if ev["status"] == "review":
            issues.append(Issue("EVENT_DURATION", "error", observed=f"{n} frames = {n}/{ctx.cfg.fps_num}s", expected=f"{ev['event']} needs {thr}; shorter => false (or fix boundaries per evidence)", **base))
        elif ev["status"] == "pending":
            issues.append(Issue("EVENT_DURATION", "review", observed=f"{n} frames, partial_start={ev['partial_start']} partial_end={ev['partial_end']}",
                                expected=f"pending: clip boundary cuts the event; below {thr} — reviewer decides, not a positive", **base))
    # overlap same type
    groups = defaultdict(list)
    for ev in ctx.events:
        groups[(ev["clip_id"], ev["driver_id"], ev["event"])].append((int(ev["start"]), int(ev["end"])))
    for (clip, drv, name), iv in groups.items():
        iv.sort()
        for i in range(len(iv)):
            for j in range(i + 1, len(iv)):
                if iv[j][0] <= iv[i][1]:
                    issues.append(Issue("EVENT_OVERLAP", "error", clip_id=clip, source_frame_start=iv[j][0], source_frame_end=min(iv[i][1], iv[j][1]),
                                        field=name, observed=f"{iv[i]} overlaps {iv[j]}", expected="same-type events of one driver never overlap",
                                        annotation_version=ctx.version))
    return issues


def check_landmarks(ctx: Ctx) -> list[Issue]:
    cfg = ctx.cfg
    issues: list[Issue] = []
    p2s = cfg.point_to_skeleton
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in ctx.landmarks:
        groups[(r["clip_id"], r["source_frame"], r["image_name"], r["group_id"])].append(r)
    faces_by_group: dict[tuple, list[dict]] = defaultdict(list)
    faces_by_image: dict[tuple, list[dict]] = defaultdict(list)
    for f in ctx.faces:
        faces_by_group[(f["clip_id"], f["source_frame"], f["image_name"], f["group_id"])].append(f)
        faces_by_image[(f["clip_id"], f["source_frame"], f["image_name"])].append(f)

    def I(rule, key, sev=None, **kw):
        clip, sf, img, gid = key
        jid, url = ctx.image_url(img)
        return Issue(rule, sev or RULES[rule], clip_id=clip, source_frame_start=int(sf), source_frame_end=int(sf), job_id=jid,
                     review_url=url, evidence_ref=f"{img} group {gid}", annotation_version=ctx.version, **kw)

    for key in sorted(set(groups) | set(faces_by_group)):
        rows = groups.get(key, [])
        faces = faces_by_group.get(key, [])
        clip, sf, img, gid = key
        face_uid = rows[0]["face_uid"] if rows else (faces[0]["face_uid"] if faces else "")
        if gid == "0":
            if rows:
                issues.append(I("BAD_GROUP", key, field="group_id", observed=f"{len({r['source_object_id'] for r in rows})} skeleton(s) without group",
                                expected="face box + 7 skeletons share one non-zero group per face"))
            continue
        if not faces:
            issues.append(I("BAD_GROUP", key, face_uid=face_uid, field="face", observed="skeletons without face box in group", expected="one face box per group"))
        elif len(faces) > 1:
            issues.append(I("BAD_GROUP", key, face_uid=face_uid, field="face", observed=f"{len(faces)} face boxes in one group", expected="one face per group (do not merge two faces)"))
        if not rows:
            continue
        # skeleton names and wrong skeleton membership
        sk_objs: dict[str, set] = defaultdict(set)
        for r in rows:
            sk_objs[r["skeleton"]].add(r["source_object_id"])
            if r["skeleton"] not in cfg.skeletons:
                issues.append(I("SCHEMA_ENUM", key, face_uid=face_uid, field="skeleton", observed=f"skeleton '{r['skeleton']}'", expected=f"one of {list(cfg.skeletons)}"))
            elif r["point_id"] == "" or int(r["point_id"]) not in cfg.skeletons[r["skeleton"]].ids:
                issues.append(I("SCHEMA_ENUM", key, face_uid=face_uid, point_id=r["point_id"], field="skeleton",
                                observed=f"point {r['point_id']} inside {r['skeleton']}",
                                expected=f"point belongs to {p2s.get(int(r['point_id'])) if str(r['point_id']).isdigit() else '?'}"))
        ids = Counter(int(r["point_id"]) for r in rows if str(r["point_id"]).isdigit())
        for pid, c in sorted(ids.items()):
            if c > 1:
                issues.append(I("DUPLICATE_POINT_ID", key, face_uid=face_uid, point_id=pid, field=p2s.get(pid, ""), observed=f"{c} copies", expected="exactly one per face"))
        for name, sk in cfg.skeletons.items():
            miss = [p for p in sk.ids if p not in ids]
            if len(miss) == len(sk.ids):
                issues.append(I("MISSING_POINT_ID", key, face_uid=face_uid, field=name, observed=f"skeleton {name} missing", expected=f"IDs {sk.ids[0]}..{sk.ids[-1]} (use outside+reason if not observable)"))
            else:
                for p in miss:
                    issues.append(I("MISSING_POINT_ID", key, face_uid=face_uid, point_id=p, field=name, observed="missing", expected="present (outside allowed)"))
        for r in rows:
            vis = r["visibility"]
            if vis == "outside":
                continue
            x, y = _num(r["x"]), _num(r["y"])
            pid = r["point_id"]
            if x is None or y is None or not math.isfinite(x) or not math.isfinite(y):
                issues.append(I("INVALID_COORD", key, face_uid=face_uid, point_id=pid, field=r["skeleton"], observed=f"x={r['x']} y={r['y']} ({vis})",
                                expected="finite pixel coordinates for visible/occluded; outside => null"))
                continue
            W, H = float(r["width"]), float(r["height"])
            if not (0 <= x <= W and 0 <= y <= H):
                issues.append(I("OUT_OF_FRAME_VISIBLE", key, face_uid=face_uid, point_id=pid, field=r["skeleton"], observed=f"({x:.1f},{y:.1f}) {vis}",
                                expected=f"inside 0..{W:g} x 0..{H:g}, or mark outside with reason"))
        # visibility per skeleton
        for name, sk in cfg.skeletons.items():
            srows = [r for r in rows if r["skeleton"] == name]
            if not srows:
                continue
            outside = [r for r in srows if r["visibility"] == "outside"]
            if outside and any(r["visibility_reason"] in ("none", "") for r in outside):
                issues.append(I("OUTSIDE_REASON", key, face_uid=face_uid, field=name, observed=f"{len(outside)} outside point(s) with visibility_reason=none",
                                expected="visibility_reason (mask/sunglasses/hand/out_of_image/...)"))
            nvis = sum(1 for r in srows if r["visibility"] == "visible")
            all_out = len(outside) == len(srows) and all(r["visibility_reason"] not in ("none", "") for r in outside)
            if nvis < sk.min_visible and not all_out:
                issues.append(I("VISIBILITY_MIN", key, face_uid=face_uid, field=name, observed=f"{nvis} visible < min {sk.min_visible}",
                                expected="review: estimated points need evidence; if no evidence mark whole cluster outside with reason"))
    # one driver face per image, unique face_uid per image
    for key, faces in faces_by_image.items():
        clip, sf, img = key
        jid, url = ctx.image_url(img)
        if not any(f["role"] == "driver" for f in faces):
            issues.append(Issue("MISSING_DRIVER", "error", clip_id=clip, source_frame_start=int(sf), source_frame_end=int(sf), field="role",
                                observed="no face with role=driver", expected="driver face labelled", evidence_ref=img, job_id=jid, review_url=url))
        uids = Counter(f["face_uid"] for f in faces if f["group_id"] != "0")
        for u, c in uids.items():
            gids = {f["group_id"] for f in faces if f["face_uid"] == u}
            if len(gids) > 1:
                issues.append(Issue("BAD_GROUP", "error", clip_id=clip, source_frame_start=int(sf), source_frame_end=int(sf), face_uid=u, field="face_uid",
                                    observed=f"face_uid in groups {sorted(gids)}", expected="one group per face", evidence_ref=img, job_id=jid, review_url=url))
    return issues


def normalization_issues(ctx: Ctx) -> list[Issue]:
    out = []
    for r in ctx.report.get("issues", []):
        i = Issue.from_row(r)
        if i.clip_id and i.source_frame_start != "" and not i.review_url:
            pass
        out.append(i)
    return out


def run_checks(work: Path, cfg: LabConfig, rules: set[str] | None = None) -> tuple[list[Issue], Ctx]:
    ctx = Ctx(work, cfg)
    if not ctx.report:
        raise FileNotFoundError(f"{work}/normalization_report.json missing — run normalize first")
    issues = normalization_issues(ctx) + check_states(ctx) + check_events(ctx) + check_landmarks(ctx)
    if rules:
        issues = [i for i in issues if i.rule_id in rules]
    return dedupe(issues), ctx
