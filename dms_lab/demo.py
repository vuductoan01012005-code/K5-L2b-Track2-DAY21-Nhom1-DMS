"""Instructor demo workflow. Reuses the shared prepare / create-tasks / normalize / check code paths.

Demo root layout (default ``demo/``): config/demo.yaml, manifests/, snapshots/, offline/, expected/,
runs/<timestamp>/ (gitignored), backups/ (gitignored). Demo media is synthetic (cartoon, no real person);
it is therefore public. Graded group gold lives only in the coach repo.
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .base_checks import run_checks
from .config import REPO_ROOT, load_config
from .cvat_build import (LabelIndex, SymbolicIndex, build_landmark_shapes, build_state_track, resolve_payload,
                         symbolize_payload)
from .cvat_labels import skeleton_labels, state_labels
from .cvat_xml import images_xml, video_xml
from .manifests import FRAME_MAP_COLS, load_manifest, read_csv, write_csv, CLIPS_COLS
from .media import sha256_file
from .normalize import run_normalize
from .prepare import anchor_name, prepare
from .report import summarize, write_html, write_issues_csv, write_json
from .timeutil import fmt_ms, pts_ms

CHECKPOINTS = ("blank", "prepared", "review_ready", "corrected")
DEMO_ANCHORS = [30, 75, 101, 130, 200, 280, 320, 370, 405, 435, 455, 470]


class DemoError(Exception):
    pass


def now_tag() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _cfg(root: Path, config: Path | None = None):
    return load_config(config or (root / "config" / "demo.yaml"))


def start_checkpoint(cfg) -> str:
    """Checkpoint the class starts from. Show-style demo (default): annotations are already in place
    (``review_ready`` = finished labels with the seeded QC-01 mistake); the instructor shows, students explore."""
    cp = cfg.get("demo.class_start_checkpoint") or "review_ready"
    if cp not in CHECKPOINTS:
        raise DemoError(f"demo.class_start_checkpoint={cp!r}; choose from {CHECKPOINTS}")
    return cp


def _sha_json(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _frame_count(root: Path, cfg) -> int:
    cid = cfg.get("demo.clip_id")
    row = next(c for c in read_csv(root / "manifests" / "clips.csv", CLIPS_COLS) if c["clip_id"] == cid)
    return int(row["frame_count"])


def build_snapshots(root: Path, cfg, truths: list, anchor_frames: list[int]) -> dict:
    cid, drv, uid = cfg.get("demo.clip_id"), cfg.get("demo.driver_id"), cfg.get("demo.face_uid")
    s_idx, l_idx = SymbolicIndex(state_labels(cfg)), SymbolicIndex(skeleton_labels(cfg))
    q = cfg.get("demo.qc01")
    attr = q["field"]
    b0, b1 = q["true_range_before"]
    a0, a1 = q["true_range_after"]
    cal01 = cfg.get("demo.calibration")["CAL-01"]
    live = cfg.get("demo.live_cluster")

    def landmarks(skip_cal01: bool, only_cal01: bool = False):
        shapes = []
        for idx, f in enumerate(anchor_frames):
            if only_cal01 and f != cal01:
                continue
            t = truths[f]
            if not t.visible:
                continue
            skip = (live,) if (skip_cal01 and f == cal01) else ()
            shapes += build_landmark_shapes(idx, t, cfg, l_idx, group=1, face_uid=uid, skip_skeletons=skip)
        return {"shapes": shapes, "tracks": []}

    gold_track = build_state_track(truths, cfg, s_idx, driver_id=drv)
    review_track = build_state_track(truths, cfg, s_idx, driver_id=drv, attr_override={f: {attr: "false"} for f in range(b1 + 1, a1 + 1)})
    prepared_track = build_state_track(truths, cfg, s_idx, driver_id=drv, attr_override={f: {attr: "false"} for f in range(a0, a1 + 1)})
    snaps = {
        "blank": {"state": {"shapes": [], "tracks": []}, "landmark": landmarks(True, only_cal01=True)},
        "prepared": {"state": {"shapes": [], "tracks": [prepared_track]}, "landmark": landmarks(False)},
        "review_ready": {"state": {"shapes": [], "tracks": [review_track]}, "landmark": landmarks(False)},
        "corrected": {"state": {"shapes": [], "tracks": [gold_track]}, "landmark": landmarks(False)},
    }
    index = {"clip_id": cid, "guideline_version": cfg.guideline_version, "created_by": "dms_lab demo prepare",
             "format": "symbolic CVAT raw annotations (names, not server IDs)", "checkpoints": {}}
    for cp, d in snaps.items():
        cp_dir = root / "snapshots" / cp
        cp_dir.mkdir(parents=True, exist_ok=True)
        for task, payload in d.items():
            (cp_dir / f"{task}.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        index["checkpoints"][cp] = {t: _sha_json(p) for t, p in d.items()}
    schema = {"taxonomy": sha256_file(cfg.resolve(cfg.raw["taxonomy"])), "skeleton": sha256_file(cfg.resolve(cfg.raw["skeleton"]))}
    index["schema_sha256"] = schema
    index["manifest_sha256"] = sha256_file(root / "manifests" / "clips.csv")
    write_json(root / "snapshots" / "index.json", index)
    return snaps


def write_offline_exports(root: Path, cfg, snaps: dict, anchor_names: list[str]) -> None:
    cid = cfg.get("demo.clip_id")
    n = _frame_count(root, cfg)
    for cp, sub in (("review_ready", "before"), ("corrected", "after")):
        d = root / "offline" / "exports" / sub
        d.mkdir(parents=True, exist_ok=True)
        (d / f"day21-demo-state-{cid}.xml").write_text(
            video_xml(snaps[cp]["state"], task_id=9001, name=f"day21-demo-state-{cid}", size=n, segments=[(90010, 0, n - 1)]), encoding="utf-8")
        (d / "day21-demo-landmark-images.xml").write_text(
            images_xml(snaps[cp]["landmark"], task_id=9002, name="day21-demo-landmark-images", frame_names=anchor_names,
                       segments=[(90020, 0, len(anchor_names) - 1)]), encoding="utf-8")
    (root / "offline" / "README.md").write_text(
        "# Offline fallback (synthetic fixture)\n\nXML files here are written by `dms_lab.cvat_xml` from the demo snapshots, "
        "not exported by a CVAT server. They carry `<synthetic_fixture>true</synthetic_fixture>` in `<meta>`. Use them only to "
        "show the normalize -> check -> compare pipeline when CVAT is unavailable; do not present them as a live round-trip.\n",
        encoding="utf-8")


def demo_prepare(root: Path, config: Path | None = None, log=print) -> dict:
    cfg = _cfg(root, config)
    if cfg.get("demo.media_mode") == "real":
        from .demo_real import RealDemoError, real_prepare
        from .real_media import MediaError
        try:
            return real_prepare(root, cfg, log=log)
        except (RealDemoError, MediaError) as e:
            raise DemoError(str(e)) from e
    # Synthetic demo: media, anchors, overlays and snapshots are built by the course team
    # (coach repo: python -m coach.demo_build --lab <this repo>). Here we only verify the media against the
    # committed manifest and derive the offline fixtures and expected flags from the committed snapshots.
    man_dir = root / "manifests"
    cid = cfg.get("demo.clip_id")
    if not (root / "media" / f"{cid}.mp4").exists():
        raise DemoError(f"demo media {root / 'media' / (cid + '.mp4')} missing: build it with the coach repo "
                        f"(python -m coach.demo_build --lab {REPO_ROOT}) — synthetic media is not rendered in the student repo")
    summ = prepare(man_dir / "clips.csv", root / "media", cfg, seed=21, log=log)
    if summ["manifest_errors"]:
        raise DemoError("manifest errors: " + "; ".join(summ["manifest_errors"]))
    snaps = {cp: {t: json.loads((root / "snapshots" / cp / f"{t}.json").read_text(encoding="utf-8")) for t in ("state", "landmark")}
             for cp in CHECKPOINTS}
    names = [r["image_name"] for r in sorted(read_csv(man_dir / "frame_map.csv", FRAME_MAP_COLS), key=lambda r: int(r["task_frame"]))
             if r.get("image_name")]
    write_offline_exports(root, cfg, snaps, names)
    overlays = sorted((root / "media" / "overlays").glob("*.png"))
    # expected flags (computed on the offline fixtures with the same QC engine)
    exp = {}
    for sub in ("before", "after"):
        work = root / "runs" / "_expected" / sub
        run_normalize(root / "offline" / "exports" / sub, work, cfg, manifest_dir=man_dir)
        issues, _ = run_checks(work, cfg)
        exp[sub] = sorted({i.issue_id: {"rule_id": i.rule_id, "severity": i.severity, "clip_id": i.clip_id,
                                        "frames": [i.source_frame_start, i.source_frame_end], "field": i.field,
                                        "observed": i.observed} for i in issues}.items())
    write_json(root / "expected" / "expected_flags.json", {"note": "computed by demo prepare on offline fixtures; same engine as live",
                                                           "before": dict(exp["before"]), "after": dict(exp["after"])})
    log(f"demo prepare: {len(names)} anchors, snapshots {list(snaps)}, overlays {len(overlays)}, "
        f"expected flags before={len(exp['before'])} after={len(exp['after'])}")
    return {"anchors": names, "expected_before": len(exp["before"]), "expected_after": len(exp["after"]), "media": summ}


# ============================================================================ preflight
def demo_preflight(root: Path, mode: str, config: Path | None = None, log=print) -> int:
    from .preflight import FAIL, PASS, WARN, _chk, print_results, run_preflight
    cfg = _cfg(root, config)
    res = run_preflight(cfg, cvat="on" if mode == "live" else "off", manifest_dir=root / "manifests", prepared=root / "media")
    idx_p = root / "snapshots" / "index.json"
    if idx_p.exists():
        idx = json.loads(idx_p.read_text())
        for cp, tasks in idx["checkpoints"].items():
            for t, h in tasks.items():
                p = root / "snapshots" / cp / f"{t}.json"
                ok = p.exists() and _sha_json(json.loads(p.read_text())) == h
                _chk(res, f"snapshot {cp}/{t} hash", PASS if ok else FAIL)
        schema_ok = idx.get("schema_sha256", {}).get("taxonomy") == sha256_file(cfg.resolve(cfg.raw["taxonomy"]))
        _chk(res, "snapshots built with current schema", PASS if schema_ok else FAIL, "" if schema_ok else "re-run demo prepare")
    else:
        _chk(res, "snapshots", FAIL, "run: python -m dms_lab demo prepare")
    for sub in ("before", "after"):
        d = root / "offline" / "exports" / sub
        _chk(res, f"offline fixture exports/{sub}", PASS if d.exists() and any(d.glob("*.xml")) else FAIL)
    tj = root / "manifests" / "tasks.json"
    if mode == "live":
        if not tj.exists():
            _chk(res, "demo tasks", WARN, "NOT_PROVISIONED — run demo provision --apply (not LIVE_READY yet)")
        else:
            from .cvat_api import CvatClient
            try:
                c = CvatClient()
                t = json.loads(tj.read_text())
                for task in t["tasks"]:
                    srv = c.task(task["task_id"])
                    ok = srv["name"] == task["name"] and srv["name"].startswith("day21-demo-")
                    _chk(res, f"task {task['name']}", PASS if ok else FAIL, f"id={task['task_id']} size={srv.get('size')}")
            except Exception as e:
                _chk(res, "demo tasks on server", FAIL, str(e)[:200])
    return print_results(res, log)


# ============================================================================ provision / reset
def _tasks(root: Path) -> dict:
    p = root / "manifests" / "tasks.json"
    if not p.exists():
        raise DemoError("demo not provisioned: run `python -m dms_lab demo provision --apply` first")
    return json.loads(p.read_text())


def _scope_guard(task: dict, allow: dict) -> None:
    tid = int(task["task_id"])
    if tid not in allow:
        raise DemoError(f"task {tid} is not in the demo allowlist (tasks.json) — refusing")
    if not str(task["name"]).startswith("day21-demo-"):
        raise DemoError(f"task {tid} name '{task['name']}' outside demo scope — refusing")


def _snapshot(root: Path, cp: str) -> dict:
    if cp not in CHECKPOINTS:
        raise DemoError(f"unknown checkpoint {cp}; choose from {CHECKPOINTS}")
    idx = json.loads((root / "snapshots" / "index.json").read_text())
    out = {}
    for t in ("state", "landmark"):
        payload = json.loads((root / "snapshots" / cp / f"{t}.json").read_text())
        if _sha_json(payload) != idx["checkpoints"][cp][t]:
            raise DemoError(f"snapshot {cp}/{t} hash mismatch — refusing to restore an unverified snapshot")
        out[t] = payload
    return out


def _target_tasks(root: Path, tj: dict, include_rt: bool = False) -> list[dict]:
    out = []
    for t in tj["tasks"]:
        if int(t.get("replica", 1)) != 1:
            continue
        out.append(t)
    return out


def _canon_for_compare(sym: dict) -> dict:
    """Comparable form of a symbolic payload (sorted attrs/elements, rounded points)."""
    def a(lst):
        return sorted(((x["spec_id"], str(x["value"])) for x in lst))

    def sh(s):
        d = {"type": s.get("type"), "frame": s["frame"], "group": s.get("group", 0), "label": s["label_id"],
             "outside": bool(s.get("outside", False)), "occluded": bool(s.get("occluded", False)),
             "points": [round(float(p), 1) for p in s.get("points", [])], "attrs": a(s.get("attributes", []))}
        if s.get("elements"):
            d["elements"] = sorted((sh(e) for e in s["elements"]), key=lambda e: e["label"])
        return d

    return {"shapes": sorted((sh(s) for s in sym.get("shapes", [])), key=lambda s: (s["frame"], s["group"], s["label"])),
            "tracks": [{"label": t["label_id"], "attrs": a(t.get("attributes", [])),
                        "shapes": [{"frame": s["frame"], "outside": bool(s["outside"]), "points": [round(float(p), 1) for p in s["points"]],
                                    "attrs": a(s.get("attributes", []))} for s in sorted(t["shapes"], key=lambda s: s["frame"])]}
                       for t in sym.get("tracks", [])]}


def demo_provision(root: Path, apply: bool, config: Path | None = None, checkpoint: str | None = None, log=print) -> dict:
    from .tasks import apply_tasks, plan_tasks, record_ids
    cfg = _cfg(root, config)
    checkpoint = checkpoint or start_checkpoint(cfg)
    plan = plan_tasks(cfg, root / "manifests", root / "media")
    log(f"[{'APPLY' if apply else 'DRY-RUN'}] projects: {plan['projects']}")
    for t in plan["tasks"]:
        log(f"  task {t['name']} ({t['type']}, {len(t['files'])} file(s))")
    if plan["missing_files"]:
        log(f"  missing files: {plan['missing_files'][:3]} -> run demo prepare")
    if not apply:
        log("dry-run only: nothing was created. Re-run with --apply.")
        return {"dry_run": True, "plan": plan}
    from .cvat_api import CvatClient
    c = CvatClient()
    res = apply_tasks(cfg, plan, root / "manifests", c, log=log)
    record_ids(res, root / "manifests", cfg, group_id="demo", update_frame_map=False)  # IDs stay in gitignored tasks.json
    tj = _tasks(root)
    snap = _snapshot(root, checkpoint)
    for t in _target_tasks(root, tj):
        cur = c.get_annotations("tasks", t["task_id"])
        if not (snap[t["type"]]["shapes"] or snap[t["type"]]["tracks"]):
            log(f"task {t['name']}: checkpoint '{checkpoint}' is empty for this task — nothing to load")
            continue
        if cur.get("shapes") or cur.get("tracks"):
            log(f"task {t['name']} already has annotations — not touching (use demo reset)")
            continue
        idx = LabelIndex(c.task_labels(t["task_id"]))
        c.put_annotations("tasks", t["task_id"], resolve_payload(snap[t["type"]], idx))
        log(f"task {t['name']}: loaded checkpoint '{checkpoint}'")
    write_cue_sheet(root, cfg, tj)
    return {"dry_run": False, "tasks": tj}


def demo_reset(root: Path, checkpoint: str | None, apply: bool, config: Path | None = None, log=print, client=None,
               only_task_ids: list[int] | None = None) -> dict:
    cfg = _cfg(root, config)
    checkpoint = checkpoint or start_checkpoint(cfg)
    tj = _tasks(root)
    allow = {int(t["task_id"]): t for t in tj["tasks"]}
    targets = _target_tasks(root, tj)
    if only_task_ids:
        for tid in only_task_ids:
            _scope_guard({"task_id": tid, "name": allow.get(int(tid), {}).get("name", "?")}, allow)
        targets = [t for t in targets if int(t["task_id"]) in set(map(int, only_task_ids))]
    snap = _snapshot(root, checkpoint)
    from .cvat_api import CvatClient
    c = client or CvatClient()
    ts = now_tag()
    bdir = root / "backups" / ts
    report = {"checkpoint": checkpoint, "apply": apply, "backup_dir": str(bdir), "tasks": []}
    for t in targets:
        _scope_guard(t, allow)
        srv = c.task(t["task_id"])
        if srv["name"] != t["name"]:
            raise DemoError(f"server task {t['task_id']} is '{srv['name']}', tasks.json says '{t['name']}' — refusing")
        idx = LabelIndex(c.task_labels(t["task_id"]))
        cur_raw = c.get_annotations("tasks", t["task_id"])
        cur_sym = symbolize_payload(cur_raw, idx)
        same = _canon_for_compare(cur_sym) == _canon_for_compare(snap[t["type"]])
        entry = {"task_id": t["task_id"], "name": t["name"], "current_objects": len(cur_raw.get("shapes", [])) + len(cur_raw.get("tracks", [])),
                 "snapshot_objects": len(snap[t["type"]]["shapes"]) + len(snap[t["type"]]["tracks"]), "already_equal": same}
        if apply:
            bdir.mkdir(parents=True, exist_ok=True)
            (bdir / f"task{t['task_id']}_{t['type']}.raw.json").write_text(json.dumps(cur_raw), encoding="utf-8")
            (bdir / f"task{t['task_id']}_{t['type']}.symbolic.json").write_text(json.dumps(cur_sym), encoding="utf-8")
            c.put_annotations("tasks", t["task_id"], resolve_payload(snap[t["type"]], idx))
            after = symbolize_payload(c.get_annotations("tasks", t["task_id"]), idx)
            entry["restored_equivalent"] = _canon_for_compare(after) == _canon_for_compare(snap[t["type"]])
            if not entry["restored_equivalent"]:
                raise DemoError(f"restore of task {t['task_id']} not equivalent to snapshot {checkpoint}; backup at {bdir}")
        report["tasks"].append(entry)
        log(f"[{'APPLY' if apply else 'DRY-RUN'}] task {t['task_id']} {t['name']}: current={entry['current_objects']} objects, "
            f"snapshot '{checkpoint}'={entry['snapshot_objects']}, equal_now={same}"
            + (f", restored_equivalent={entry.get('restored_equivalent')}" if apply else ""))
    if apply:
        write_json(bdir / "reset_report.json", report)
    return report


def restore_backup(root: Path, backup_dir: Path, client=None, log=print) -> None:
    tj = _tasks(root)
    allow = {int(t["task_id"]): t for t in tj["tasks"]}
    from .cvat_api import CvatClient
    c = client or CvatClient()
    for p in sorted(Path(backup_dir).glob("task*_*.symbolic.json")):
        tid = int(p.name[4:].split("_", 1)[0])
        _scope_guard(allow.get(tid, {"task_id": tid, "name": "?"}), allow)
        idx = LabelIndex(c.task_labels(tid))
        c.put_annotations("tasks", tid, resolve_payload(json.loads(p.read_text()), idx))
        log(f"restored task {tid} from {p.name}")


def write_cue_sheet(root: Path, cfg, tj: dict) -> Path:
    host = tj.get("host", "")
    cid = cfg.get("demo.clip_id")
    st = next(t for t in tj["tasks"] if t["type"] == "state" and t["replica"] == 1)
    media = "REAL media (private, local CVAT only)" if cfg.get("demo.media_mode") == "real" else "synthetic media"
    lm = next(t for t in tj["tasks"] if t["type"] == "landmark" and t["replica"] == 1)
    sj, lj = st["jobs"][0]["id"], lm["jobs"][0]["id"]
    man = load_manifest(root / "manifests")
    anchors = sorted((r for r in man.frame_map if r.get("image_name")), key=lambda r: lm["frame_names"].index(r["image_name"]))
    for r in anchors:
        r["task_frame"] = lm["frame_names"].index(r["image_name"])
    cal = {str(v): k for k, v in cfg.get("demo.calibration").items()}
    lines = [f"# LIVE cue sheet ({media}) — generated {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
             "", f"CVAT: {host}  ·  projects: {', '.join(f'{k}={v}' for k, v in tj['projects'].items())}", "",
             "| What | Task | Job | URL (verified format /tasks/<t>/jobs/<j>?frame=<n>) |", "|---|---|---|---|",
             f"| VID-01 state track | {st['task_id']} | {sj} | {host}/tasks/{st['task_id']}/jobs/{sj} |",
             f"| Landmark images | {lm['task_id']} | {lj} | {host}/tasks/{lm['task_id']}/jobs/{lj} |", "",
             "## Landmark task frames", "", "| task_frame | image | source_frame | case | URL |", "|---|---|---|---|---|"]
    for r in anchors:
        f = int(r["source_frame"])
        case = cal.get(r["image_name"]) or cal.get(str(f), "")
        lines.append(f"| {r['task_frame']} | {r['image_name']} | {f} | {case} | {host}/tasks/{lm['task_id']}/jobs/{lj}?frame={r['task_frame']} |")
    lines += ["", "## VID-01 frames to open", "", "| frame | what | URL |", "|---|---|---|"]
    cue = [tuple(x) for x in cfg.get("demo.cue")] if cfg.get("demo.cue") else None
    for f, what in cue or ((99, "blink starts (half)"), (100, "blink closed 100-103: event false"), (149, "last half before closure"),
                    (150, "eyes_closed TRUE starts (QC-01: before-export has true only to 164)"), (164, "seeded wrong end (15 frames)"),
                    (165, "QC-01 fix: set eyes_closed_event=true here"), (241, "eyes_closed FALSE (end+1)"), (260, "yawn starts"),
                    (301, "yawn false"), (305, "head down / gaze other: NOT phone"), (340, "phone event starts"), (400, "phone false (looking road)"),
                    (410, "track outside 410-419"), (420, "mask: mouth occluded"), (450, "hand over right eye"), (466, "closure to clip end: partial_end, pending")):
        lines.append(f"| {f} | {what} | {host}/tasks/{st['task_id']}/jobs/{sj}?frame={f} |")
    p = root / "runs" / "LIVE_CUE_SHEET.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


# ============================================================================ compare
def _issue_map(rep_dir: Path) -> dict[str, dict]:
    p = rep_dir / "issues.csv"
    if not p.exists():
        raise DemoError(f"missing {p}")
    with p.open(newline="", encoding="utf-8") as f:
        return {r["issue_id"]: r for r in csv.DictReader(f)}


def compare_reports(before: Path, after: Path, work_before: Path, work_after: Path, out: Path, adjudication: Path | None = None,
                    cfg=None) -> dict:
    nb = json.loads((work_before / "normalization_report.json").read_text())
    na = json.loads((work_after / "normalization_report.json").read_text())
    sb = json.loads((before / "summary.json").read_text())
    sa = json.loads((after / "summary.json").read_text())
    scope_errors = []
    if nb["manifest_sha256"].get("clips.csv") != na["manifest_sha256"].get("clips.csv"):
        scope_errors.append("different clips manifest")
    if nb["schema_sha256"] != na["schema_sha256"]:
        scope_errors.append("different schema")
    if nb["guideline_version"] != na["guideline_version"]:
        scope_errors.append("different guideline_version")
    if sorted(nb.get("clips", {})) != sorted(na.get("clips", {})):
        scope_errors.append("different clip set")
    if sb["meta"].get("rules") != sa["meta"].get("rules"):
        scope_errors.append("different rule set")
    if scope_errors:
        raise DemoError("compare scope mismatch: " + "; ".join(scope_errors))
    ib, ia = _issue_map(before), _issue_map(after)
    resolved = sorted(set(ib) - set(ia))
    new = sorted(set(ia) - set(ib))
    remaining = sorted(set(ib) & set(ia))
    adj = yaml.safe_load(adjudication.read_text()) if adjudication and adjudication.exists() else {"decisions": []}

    def decision(row):
        for d in adj.get("decisions", []):
            if d["rule_id"] == row["rule_id"] and d.get("field", row["field"]) == row["field"] and \
                    int(d["frames"][0]) == int(row["source_frame_start"] or -1) and int(d["frames"][1]) == int(row["source_frame_end"] or -1):
                return d
        return None

    rows = []
    for k, label in ((resolved, "resolved"), (new, "new"), (remaining, "remaining")):
        for iid in k:
            r = ib.get(iid) or ia.get(iid)
            d = decision(r)
            rows.append({"issue_id": iid, "change": label, "rule_id": r["rule_id"], "severity": r["severity"], "clip_id": r["clip_id"],
                         "frames": f"{r['source_frame_start']}..{r['source_frame_end']}", "field": r["field"],
                         "decision": d["decision"] if d else "not_adjudicated", "reason": d.get("reason", "") if d else "",
                         "root_cause": (d.get("root_cause") if d else None) or iid})
    units = sa.get("units_checked", {})
    confirmed_before = len({r["root_cause"] for r in rows if r["change"] in ("resolved", "remaining") and r["decision"] == "confirmed"})
    confirmed_after = len({r["root_cause"] for r in rows if r["change"] in ("new", "remaining") and r["decision"] == "confirmed"})
    unadjudicated_after = [r for r in rows if r["change"] in ("new", "remaining") and r["decision"] == "not_adjudicated"]
    comp = {"before": str(before), "after": str(after), "same_scope": True,
            "manifest_sha256": nb["manifest_sha256"].get("clips.csv"), "guideline_version": nb["guideline_version"],
            "rules": sa["meta"].get("rules"), "units_checked": units,
            "flags_before": len(ib), "flags_after": len(ia), "resolved": len(resolved), "new": len(new), "remaining": len(remaining),
            "confirmed_errors_before": confirmed_before, "confirmed_errors_after": confirmed_after,
            "unadjudicated_after": len(unadjudicated_after), "issues": rows,
            "note": "Fewer flags does not prove accuracy. Only adjudicated flags count as errors; same manifest/rules/sample required."}
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "comparison.json", comp)
    md = [f"# Before/after comparison", "", f"Scope: manifest {comp['manifest_sha256'][:12]}, guideline {comp['guideline_version']}, same rules.", "",
          f"Flags before **{len(ib)}** → after **{len(ia)}** (resolved {len(resolved)}, new {len(new)}, remaining {len(remaining)}).",
          f"Confirmed errors before {confirmed_before} → after {confirmed_after}; unadjudicated after: {len(unadjudicated_after)}.", "",
          "| change | rule | sev | clip | frames | field | decision |", "|---|---|---|---|---|---|---|"]
    md += [f"| {r['change']} | {r['rule_id']} | {r['severity']} | {r['clip_id']} | {r['frames']} | {r['field']} | {r['decision']} |" for r in rows]
    md += ["", comp["note"]]
    (out / "comparison.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return comp


def write_qc_outputs(out: Path, comp: dict, units: dict, version: str, clip_id: str) -> dict:
    from .qc import QC_ITEMS, Layer, QCInput, decide, QC_FORM_COLS
    rows = comp["issues"]
    LM = {"SCHEMA_ENUM", "DUPLICATE_POINT_ID", "MISSING_POINT_ID", "INVALID_COORD", "BAD_GROUP", "OUT_OF_FRAME_VISIBLE",
          "OUTSIDE_REASON", "VISIBILITY_MIN"}

    def layer_of(r):
        if r["rule_id"].startswith("EVENT"):
            return "B_events"
        return "A_landmark_points" if r["rule_id"] in LM else "A_state_frames"

    def confirmed(layer, phase):
        keep = ("resolved", "remaining") if phase == "before" else ("new", "remaining")
        return len({r["root_cause"] for r in rows if r["change"] in keep and r["decision"] == "confirmed" and layer_of(r) == layer})

    out_d = {}
    for phase in ("before", "after"):
        unres = sum(1 for r in rows if r["change"] in (("resolved", "remaining") if phase == "before" else ("new", "remaining"))
                    and r["decision"] == "not_adjudicated" and r["severity"] in ("blocker", "error"))
        layers = [Layer("A_state_frames", int(units.get("state_frames_visible", 0)), confirmed("A_state_frames", phase)),
                  Layer("A_landmark_points", int(units.get("landmark_points", 0)), confirmed("A_landmark_points", phase)),
                  Layer("B_events", int(units.get("events", 0)), confirmed("B_events", phase), critical_unresolved=unres)]
        out_d[phase] = decide(QCInput(layers=layers))
    form = []
    for item, desc in QC_ITEMS.items():
        hits = [r for r in rows if (item in ("B2", "B3") and r["rule_id"] == "EVENT_DURATION" and r["severity"] == "error") or
                (item == "B4" and r["rule_id"] == "EVENT_STATE_CONFLICT") or (item == "B6" and r["rule_id"] == "EVENT_DURATION" and r["severity"] == "review")
                or (item == "A6" and r["rule_id"] in ("VISIBILITY_MIN", "BAD_GROUP", "MISSING_POINT_ID", "DUPLICATE_POINT_ID")) or
                (item == "A1" and r["rule_id"] in ("SCHEMA_ENUM", "EYE_AGGREGATE_MISMATCH"))]
        res = "fail_fixed" if any(h["change"] == "resolved" and h["decision"] == "confirmed" for h in hits) else \
            ("review_ok" if hits and all(h["decision"] in ("false_positive", "accepted_pending") for h in hits) else
             ("open" if any(h["decision"] == "not_adjudicated" for h in hits) else "pass"))
        form.append({"layer": item[0], "item_id": item, "clip_id": clip_id, "sample_id": "all", "result": res,
                     "issue_id": ";".join(h["issue_id"] for h in hits), "evidence": desc, "reviewer": "instructor-demo",
                     "reviewed_at": datetime.now(timezone.utc).date().isoformat(), "version": version})
    write_csv(out / "qc_form.csv", QC_FORM_COLS, form)
    summary = {"per_layer_units": units, "decision_before": out_d["before"], "decision_after": out_d["after"],
               "note": "Sample-based decision on the demo clip; not a product claim."}
    write_json(out / "qc_summary.json", summary)
    return summary


def latest_run(root: Path) -> Path | None:
    runs = sorted(p for p in (root / "runs").glob("2*") if p.is_dir()) if (root / "runs").exists() else []
    return runs[-1] if runs else None


def demo_compare(root: Path, run: Path | None = None, config: Path | None = None, log=print) -> dict:
    cfg = _cfg(root, config)
    run = run or latest_run(root)
    if run is None:
        raise DemoError("no run found under demo/runs — run normalize/check into demo/runs/<tag>/... first")
    comp = compare_reports(run / "reports" / "before", run / "reports" / "after", run / "work" / "before", run / "work" / "after",
                           run / "reports", root / "expected" / "adjudication.yaml", cfg)
    units = json.loads((run / "reports" / "after" / "summary.json").read_text())["units_checked"]
    qs = write_qc_outputs(run / "reports", comp, units, comp["manifest_sha256"][:12], cfg.get("demo.clip_id"))
    log(f"compare: flags {comp['flags_before']} -> {comp['flags_after']} (resolved {comp['resolved']}, new {comp['new']}, "
        f"remaining {comp['remaining']}); decision before={qs['decision_before']['decision']} after={qs['decision_after']['decision']}")
    log(f"wrote {run / 'reports' / 'comparison.json'}, comparison.md, qc_form.csv, qc_summary.json")
    return comp


# ============================================================================ normalize+check helper
def norm_check(inp: Path, work: Path, rep: Path, cfg, manifest_dir: Path) -> tuple[list, dict]:
    from .cli_helpers import write_check_outputs
    run_normalize(inp, work, cfg, manifest_dir=manifest_dir)
    issues, ctx = run_checks(work, cfg)
    summary = write_check_outputs(issues, ctx, rep, cfg)
    return issues, summary


def _expected_ok(issues, expected: dict) -> tuple[bool, list, list]:
    got = {i.issue_id for i in issues}
    exp = set(expected)
    return got == exp, sorted(exp - got), sorted(got - exp)


# ============================================================================ rehearse
def demo_rehearse(root: Path, mode: str, config: Path | None = None, log=print) -> dict:
    cfg = _cfg(root, config)
    run = root / "runs" / f"{now_tag()}-rehearse-{mode}"
    expected = json.loads((root / "expected" / "expected_flags.json").read_text())
    gates: dict[str, dict] = {}
    t0 = datetime.now(timezone.utc)
    man_dir = root / "manifests"
    if mode == "offline":
        for sub in ("before", "after"):
            shutil.copytree(root / "offline" / "exports" / sub, run / "exports" / sub)
            issues, _ = norm_check(run / "exports" / sub, run / "work" / sub, run / "reports" / sub, cfg, man_dir)
            ok, missing, extra = _expected_ok(issues, expected[sub])
            gates[f"offline_{sub}_flags"] = {"pass": ok, "missing": missing, "unexpected": extra, "flags": len(issues)}
        comp = demo_compare(root, run, config, log=log)
        q = cfg.get("demo.qc01")
        qc01_before = any(r["rule_id"] == q["rule"] and r["change"] == "resolved" for r in comp["issues"])
        gates["D08_offline"] = {"pass": all(g["pass"] for g in gates.values()) and qc01_before and comp["new"] == 0,
                                "detail": "synthetic fixture only — not a live round-trip"}
    else:
        gates.update(_rehearse_live(root, cfg, run, expected, log))
    elapsed = (datetime.now(timezone.utc) - t0).total_seconds()
    result = {"mode": mode, "run": str(run), "elapsed_s": round(elapsed, 1), "gates": gates,
              "python": sys.version.split()[0], "started": t0.isoformat(timespec="seconds")}
    write_json(run / "rehearsal.json", result)
    status = "PASS" if all(g.get("pass") in (True, "manual", "external") for g in gates.values()) else "FAIL"
    line = f"| {t0.strftime('%Y-%m-%d %H:%M')} UTC | {mode} | {status} | {elapsed:.0f}s | " + \
           ", ".join(f"{k}={'ok' if v.get('pass') is True else v.get('pass')}" for k, v in gates.items()) + f" | {run.name} |\n"
    log_p = root / "REHEARSAL_LOG.md"
    if log_p.exists():
        with log_p.open("a", encoding="utf-8") as f:
            f.write(line)
    log(f"rehearse {mode}: {status} in {elapsed:.0f}s — {run / 'rehearsal.json'}")
    for k, v in gates.items():
        log(f"  {k}: {v.get('pass')} {('— ' + str(v.get('detail'))) if v.get('detail') else ''}")
    return result


def _rehearse_live(root: Path, cfg, run: Path, expected: dict, log) -> dict:
    from .cvat_api import CvatClient, CvatError
    from .tasks import apply_tasks, plan_tasks
    c = CvatClient()
    man_dir = root / "manifests"
    tj = _tasks(root)
    gates: dict[str, dict] = {}
    targets = _target_tasks(root, tj)
    # D02 isolation / idempotent provisioning
    plan = plan_tasks(cfg, man_dir, root / "media")
    again = apply_tasks(cfg, plan, man_dir, c, log=lambda *_: None)
    same_ids = sorted(t["task_id"] for t in again["tasks"]) == sorted(t["task_id"] for t in tj["tasks"])
    names_ok = all(t["name"].startswith("day21-demo-") for t in again["tasks"])
    gates["D02_isolation"] = {"pass": same_ids and names_ok, "detail": f"re-provision reused ids={same_ids}; no student accounts on the demo server (students use their own CVAT)"}
    # backup current state
    pre = demo_reset(root, "corrected", apply=False, config=None, log=lambda *_: None, client=c)
    backup = root / "backups" / f"{now_tag()}-pre-rehearsal"
    backup.mkdir(parents=True, exist_ok=True)
    for t in targets:
        idx = LabelIndex(c.task_labels(t["task_id"]))
        (backup / f"task{t['task_id']}_{t['type']}.symbolic.json").write_text(
            json.dumps(symbolize_payload(c.get_annotations("tasks", t["task_id"]), idx)), encoding="utf-8")
    try:
        # D07 reset: dry-run no change, apply twice, refuse foreign task
        snap_before = {t["task_id"]: json.dumps(symbolize_payload(c.get_annotations("tasks", t["task_id"]), LabelIndex(c.task_labels(t["task_id"]))), sort_keys=True) for t in targets}
        demo_reset(root, "blank", apply=False, log=lambda *_: None, client=c)
        snap_after = {t["task_id"]: json.dumps(symbolize_payload(c.get_annotations("tasks", t["task_id"]), LabelIndex(c.task_labels(t["task_id"]))), sort_keys=True) for t in targets}
        r1 = demo_reset(root, "review_ready", apply=True, log=lambda *_: None, client=c)
        r2 = demo_reset(root, "review_ready", apply=True, log=lambda *_: None, client=c)
        refused = False
        try:
            demo_reset(root, "blank", apply=True, log=lambda *_: None, client=c, only_task_ids=[999999])
        except DemoError:
            refused = True
        gates["D07_reset"] = {"pass": snap_before == snap_after and all(x.get("restored_equivalent") for x in r1["tasks"] + r2["tasks"]) and refused,
                              "detail": f"dry-run unchanged={snap_before == snap_after}, apply x2 equivalent, foreign task refused={refused}"}
        # D06 before: export from CVAT (state at review_ready)
        exp_dir = run / "exports" / "before"
        for t in targets:
            fmt = cfg.get("cvat.video_export_format") if t["type"] == "state" else cfg.get("cvat.image_export_format")
            c.export_annotations("tasks", t["task_id"], fmt, exp_dir / f"{t['name']}.zip")
        ib, _ = norm_check(exp_dir, run / "work" / "before", run / "reports" / "before", cfg, man_dir)
        okb, mb, xb = _expected_ok(ib, expected["before"])
        q = cfg.get("demo.qc01")
        qc01 = [i for i in ib if i.rule_id == q["rule"] and i.severity == "error"]
        loc_ok = bool(qc01) and [qc01[0].source_frame_start, qc01[0].source_frame_end] == q["true_range_before"] and bool(qc01[0].review_url)
        # D06 after: apply the fix (API stands in for the UI edit), export again
        demo_reset(root, "corrected", apply=True, log=lambda *_: None, client=c)
        exp_a = run / "exports" / "after"
        for t in targets:
            fmt = cfg.get("cvat.video_export_format") if t["type"] == "state" else cfg.get("cvat.image_export_format")
            c.export_annotations("tasks", t["task_id"], fmt, exp_a / f"{t['name']}.zip")
        ia, _ = norm_check(exp_a, run / "work" / "after", run / "reports" / "after", cfg, man_dir)
        oka, ma, xa = _expected_ok(ia, expected["after"])
        comp = demo_compare(root, run, log=log)
        gates["D06_qc_live"] = {"pass": okb and oka and loc_ok and comp["new"] == 0,
                                "detail": f"QC-01 at {q['true_range_before']} url={qc01[0].review_url if qc01 else None}; fix applied via API (UI edit is MANUAL in class)",
                                "before_missing": mb, "before_unexpected": xb, "after_missing": ma, "after_unexpected": xa}
        # D03 round-trip: import exported XML into replica tasks, re-export, compare normalized output
        gates["D03_roundtrip"] = _roundtrip(root, cfg, c, run, targets, log)
    finally:
        restore_backup(root, backup, client=c, log=lambda *_: None)
        log(f"restored pre-rehearsal annotations from {backup}")
    gates["D04_ui"] = {"pass": "external", "detail": "show-style demo: every cued job/frame is opened in the real UI by "
                       "scripts/ui_show_check.py (screenshots = offline show deck); hands-on UI steps are student exploration (STUDENT_LAB.md §5.1)"}
    return gates


def _roundtrip(root: Path, cfg, c, run: Path, targets: list[dict], log) -> dict:
    from .cvat_api import CvatError
    tj = _tasks(root)
    rt_results = {}
    for t in targets:
        rt_name = t["name"].replace("day21-demo-", "day21-demo-rt-", 1)
        found = c.find_tasks(rt_name, t["project_id"])
        if found and found[0].get("size"):
            rt = found[0]
        else:
            rt = found[0] if found else c.create_task(rt_name, t["project_id"])
            files = [Path(f) for f in t["files"]]
            c.upload_data(rt["id"], files, image_quality=95)
            rt = c.task(rt["id"])
        allow_rt = rt["name"].startswith("day21-demo-rt-")
        if not allow_rt:
            raise DemoError("round-trip replica outside demo scope")
        c.delete_annotations("tasks", rt["id"])
        src_zip = run / "exports" / "before" / f"{t['name']}.zip"
        c.import_annotations("tasks", rt["id"], cfg.get("cvat.import_format"), src_zip)
        fmt = cfg.get("cvat.video_export_format") if t["type"] == "state" else cfg.get("cvat.image_export_format")
        rt_zip = run / "exports" / "roundtrip" / f"{rt_name}.zip"
        c.export_annotations("tasks", rt["id"], fmt, rt_zip)
        rt_results[t["type"]] = {"replica_task": rt["id"], "zip": str(rt_zip)}
    # normalize replica exports with a manifest that maps replica task ids -> same clip
    rt_man = run / "rt_manifest"
    shutil.copytree(root / "manifests", rt_man)
    fm = read_csv(rt_man / "frame_map.csv", FRAME_MAP_COLS)
    st_rt = rt_results["state"]["replica_task"]
    for r in fm:
        if not r.get("image_name"):
            r["task_id"] = st_rt
    write_csv(rt_man / "frame_map.csv", FRAME_MAP_COLS, fm)
    (rt_man / "assignments.csv").unlink(missing_ok=True)
    run_normalize(run / "exports" / "roundtrip", run / "work" / "roundtrip", cfg, manifest_dir=rt_man)
    diffs = {}
    for name in ("states.csv", "events.csv", "landmarks.csv", "unknown.csv"):
        a = _csv_rows(run / "work" / "before" / name)
        b = _csv_rows(run / "work" / "roundtrip" / name)
        drop = ("source_object_id", "task_id", "source_export_sha256", "explicit")
        norm = lambda rows: sorted(tuple((k, v) for k, v in sorted(r.items()) if k not in drop) for r in rows)
        diffs[name] = norm(a) == norm(b)
    ok = all(diffs.values())
    return {"pass": ok, "detail": f"import(CVAT 1.1)->export equivalence per file: {diffs} (explicit-keyframe flag excluded: importer re-keys)",
            "replicas": rt_results}


def _csv_rows(p: Path) -> list[dict]:
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))
