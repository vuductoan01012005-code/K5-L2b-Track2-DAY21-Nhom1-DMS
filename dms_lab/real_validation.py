"""``demo verify-real``: real-data gates R01-R09 (+ D01-D10 roll-up) for the private real-media demo root (plan v1.2 §9.1.6).

Dry-run: config, approvals, manifests, hashes, versions, scope; lists the server operations it would do. No writes.
Apply:  only touches tasks in <root>/manifests/tasks.json (prefix day21-demo-*) and their ``day21-demo-rt-*`` replicas;
        every write is preceded by a backup and the demo is restored to the class start checkpoint at the end.
Statuses per gate: PASS | FAIL | BLOCKED | PENDING_MANUAL. Seeded defects found by the checker count as PASS.
Outputs: <root>/reports/real_validation.json and <root>/REAL_DEMO_VALIDATION.md (no credentials, no media).
"""
from __future__ import annotations

import json
import platform
import shutil
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .acquire import AcqBlocked, _sha, acquire, load_approved, read_manifest
from .config import REPO_ROOT
from .manifests import FRAME_MAP_COLS, load_manifest, read_csv, write_csv
from .media import probe_video, sha256_file

PASS, FAIL, BLOCKED, PENDING = "PASS", "FAIL", "BLOCKED", "PENDING_MANUAL"


def _run(cmd: list[str], cwd: Path = REPO_ROOT, timeout: int = 900) -> dict:
    t0 = datetime.now(timezone.utc)
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        out = (r.stdout + r.stderr).strip().splitlines()
        return {"command": " ".join(cmd), "exit_code": r.returncode, "tail": out[-3:], "seconds": (datetime.now(timezone.utc) - t0).total_seconds()}
    except Exception as e:  # noqa: BLE001
        return {"command": " ".join(cmd), "exit_code": -1, "tail": [str(e)[:200]]}


def _gate(gid: str, status: str, expected: str, observed: str, evidence: list | None = None, command: str = "",
          exit_code: int | None = None) -> dict:
    return {"gate": gid, "status": status, "expected": expected, "observed": observed, "evidence": evidence or [],
            "command": command, "exit_code": exit_code}


class _NoExternalNet:
    """Block every non-loopback connection inside the process (offline-fallback proof; localhost CVAT stays allowed)."""

    def __init__(self):
        self.attempts: list[str] = []

    def __enter__(self):
        self._orig = socket.socket.connect
        guard = self

        def connect(sock, addr):
            host = addr[0] if isinstance(addr, tuple) else str(addr)
            if host not in ("127.0.0.1", "::1", "localhost") and not str(host).startswith("/"):
                guard.attempts.append(str(host))
                raise OSError(f"external network blocked by verify-real offline guard: {host}")
            return guard._orig(sock, addr)
        socket.socket.connect = connect
        return self

    def __exit__(self, *exc):
        socket.socket.connect = self._orig


# ---------------------------------------------------------------------------- gates
def r01(root: Path, rep: dict) -> dict:
    rows = read_manifest(root)
    vids = [r for r in rows if r["status"] in ("OK", "CACHE_HIT") and Path(r["private_path"]).suffix.lower() in (".mp4", ".avi", ".mkv")]
    bad = [r["source_file_id"] for r in vids + [r for r in rows if r["source_file_id"].endswith(".zip")]
           if _sha(root / r["private_path"]) != r["sha256"]]
    acq_rep = json.loads((root / "acquisition" / "acquisition_report.json").read_text()) if (root / "acquisition" / "acquisition_report.json").exists() else {"runs": []}
    http = [f for run in acq_rep["runs"] if run["mode"] == "apply" for f in run["files"] if f.get("status") == "OK" and f.get("url")]
    cache = [f for run in acq_rep["runs"] if run["mode"] == "apply" for f in run["files"] if f.get("status") == "CACHE_HIT"]
    local = [r for r in rows if r["acquisition_mode"] == "approved_local"]
    blocked = {}
    for s in ("nitymed", "yawdd", "dmd2026"):
        res = acquire(root, s, apply=False, log=lambda *_: None)
        blocked[s] = res["status"]
    t = _run([sys.executable, "-m", "pytest", "-q", "tests/test_acquire.py"])
    approved = load_approved(root)
    perm = all(approved.get(r["source_id"], {}).get("permission_ref") == r["permission_ref"] for r in vids)
    ok = bool(vids) and not bad and bool(http) and bool(cache) and perm and t["exit_code"] == 0 and all(v == "BLOCKED_ACCESS" for v in blocked.values())
    rep["sources"] = [{"source_file_id": r["source_file_id"], "source_id": r["source_id"], "license": r["license"], "sha256": r["sha256"],
                       "bytes": int(r["byte_count"]), "bytes_downloaded": int(r["bytes_downloaded"] or 0), "mode": r["acquisition_mode"],
                       "acquired_at": r["acquired_at"]} for r in vids + [x for x in rows if x["source_file_id"].endswith(".zip")]]
    rep["sources_local_files"] = len(local)
    rep["download_bytes_total"] = sum(int(r["bytes_downloaded"] or 0) for r in rows)
    return _gate("R01", PASS if ok else FAIL, "real video acquired with hash/licence/permission; HTTP download + cache hit; mock rejects",
                 f"videos={len(vids)} hash_mismatch={bad} http_files={len(http)} cache_hits={len(cache)} local_files={len(local)} "
                 f"form/login sources={blocked} mock_tests_exit={t['exit_code']} ({'; '.join(t['tail'][-1:])})",
                 ["acquisition/download_manifest.csv", "acquisition/acquisition_report.json"], t["command"], t["exit_code"])


def r02(root: Path, cfg) -> dict:
    cid = cfg.get("demo.clip_id")
    meta = json.loads((root / "acquisition" / "derived" / f"{cid}.mapping.json").read_text())
    pr = probe_video(root / "media" / f"{cid}.mp4")
    man = load_manifest(root / "manifests")
    clip = man.clips[cid]
    lo, hi = 12 * 30, 20 * 30
    stills = [r for r in man.frame_map if r["clip_id"] == "cal-real"]
    smap = read_csv(root / "manifests" / "source_map.csv", ["clip_id", "image_name", "sha256", "source_file_id"])
    acq = {r["source_file_id"]: r for r in read_manifest(root)}
    still_ok = all(sha256_file(root / "media" / "anchors" / s["image_name"]) == s["sha256"] == acq[s["source_file_id"]]["sha256"]
                   for s in smap if s["clip_id"] == "cal-real")
    t = _run([sys.executable, "-m", "pytest", "-q", "tests/test_real_media.py"])
    ok = (pr["cfr"] and pr["r_frame_rate"] == "30" and lo <= pr["frame_count"] <= hi and meta["mapping"]["ok"]
          and sha256_file(root / "media" / f"{cid}.mp4") == clip["sha256"] and len(stills) == 3 and still_ok and t["exit_code"] == 0)
    return _gate("R02", PASS if ok else FAIL, "clip 12-20 s CFR30 step 1; pixel-verified task->source map; 3 real calibration stills",
                 f"{pr['frame_count']} frames r={pr['r_frame_rate']} CFR={pr['cfr']}, source frames {meta['source_start_frame']}..{meta['source_end_frame']} "
                 f"(no resample: native 30 fps), mapping samples ok={meta['mapping']['ok']} ({len(meta['mapping']['samples'])}), stills={len(stills)} "
                 f"bytes==source {still_ok}; corrupt/missing-PTS tests exit={t['exit_code']}",
                 [f"acquisition/derived/{cid}.mapping.json", "manifests/source_map.csv", "manifests/frame_map.csv"], t["command"], t["exit_code"])


def r03(root: Path, rep: dict, run_full_pytest: bool) -> dict:
    h1 = _run([sys.executable, "-m", "dms_lab", "--help"])
    h2 = _run([sys.executable, "-m", "dms_lab", "demo", "--help"])
    ff = _run(["ffmpeg", "-version"])
    rep["versions"] = {"python": sys.version.split()[0], "ffmpeg": (ff["tail"] and subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.splitlines()[0])}
    try:
        from .cvat_api import CvatClient
        rep["versions"]["cvat"] = CvatClient().about().get("version")
    except Exception as e:  # noqa: BLE001
        rep["versions"]["cvat"] = f"unreachable: {str(e)[:80]}"
    import cv2, numpy, requests  # noqa: E401
    rep["versions"].update({"opencv": cv2.__version__, "numpy": numpy.__version__, "requests": requests.__version__})
    g = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip())
    rep["git_commit"], rep["git_dirty"] = g, dirty
    pt = _run([sys.executable, "-m", "pytest", "-q"]) if run_full_pytest else {"command": "pytest (skipped in dry-run)", "exit_code": None, "tail": []}
    rep["pytest"] = pt
    ok = h1["exit_code"] == 0 and h2["exit_code"] == 0 and ff["exit_code"] == 0 and (pt["exit_code"] in (0, None))
    st = PASS if ok and pt["exit_code"] == 0 else (FAIL if not ok else PENDING)
    return _gate("R03", st, "installed CLI/help, FFmpeg, CVAT version, full pytest on the real interpreter",
                 f"help={h1['exit_code']}/{h2['exit_code']} ffmpeg={ff['exit_code']} cvat={rep['versions'].get('cvat')} commit={g[:10]}"
                 f"{' (dirty)' if dirty else ''} pytest: {' '.join(pt['tail'][-1:]) or 'not run'}", [], pt["command"], pt["exit_code"])


def r04(root: Path, cfg, c, apply: bool) -> dict:
    from .demo import _tasks
    from .tasks import apply_tasks, plan_tasks, verify_task_media
    tj = _tasks(root)
    obs, ok = [], True
    plan = plan_tasks(cfg, root / "manifests", root / "media")
    want = {t["name"]: t for t in plan["tasks"]}
    for t in tj["tasks"]:
        srv = c.task(t["task_id"])
        p = want.get(t["name"])
        size_ok = p is not None and srv["size"] == len(p["files"]) if t["type"] == "landmark" else srv["size"] == 480
        try:
            verify_task_media(c, srv, p)
            media_ok = True
        except Exception as e:  # noqa: BLE001
            media_ok = False
            obs.append(str(e)[:120])
        labels = sorted(l["name"] for l in c.task_labels(t["task_id"]) if not l.get("parent_id"))
        ok &= bool(size_ok and media_ok and srv["name"].startswith("day21-demo-real-"))
        obs.append(f"{t['name']} id={t['task_id']} size={srv['size']} media_verified={media_ok} labels={len(labels)}")
    if apply:
        again = apply_tasks(cfg, plan, root / "manifests", c, log=lambda *_: None)
        same = sorted(x["task_id"] for x in again["tasks"]) == sorted(x["task_id"] for x in tj["tasks"])
        ok &= same
        obs.append(f"re-provision reused ids={same}")
    return _gate("R04", PASS if ok else FAIL, "state video + landmark images from the R02 clip on CVAT, frames/schema/media verified, no duplicates",
                 "; ".join(obs), ["manifests/tasks.json (private)"], "demo provision --apply (re-run)" if apply else "")


def _export_norm(c, cfg, root, targets, out: Path, man_dir: Path):
    from .demo import norm_check
    for t in targets:
        fmt = cfg.get("cvat.video_export_format") if t["type"] == "state" else cfg.get("cvat.image_export_format")
        c.export_annotations("tasks", t["task_id"], fmt, out / "exports" / f"{t['name']}.zip")
    return norm_check(out / "exports", out / "work", out / "reports", cfg, man_dir)


def _csv_eq(a: Path, b: Path, drop=("source_object_id", "task_id", "source_export_sha256", "explicit")) -> bool:
    import csv
    def rows(p):
        with p.open(newline="", encoding="utf-8") as f:
            return sorted(tuple((k, v) for k, v in sorted(r.items()) if k not in drop) for r in csv.DictReader(f))
    return rows(a) == rows(b)


def r05(root: Path, cfg, c, run: Path, targets) -> tuple[dict, dict]:
    from .demo import demo_reset
    review = yaml.safe_load((root / "reference" / "review.yaml").read_text()) or {}
    demo_reset(root, "corrected", apply=True, log=lambda *_: None, client=c)
    issues, _ = _export_norm(c, cfg, root, targets, run / "gold", root / "manifests")
    exp_after = root / "runs" / "_expected" / "after"
    eq = {n: _csv_eq(run / "gold" / "work" / n, exp_after / n) for n in ("states.csv", "events.csv", "landmarks.csv", "unknown.csv")}
    import csv
    lm = list(csv.DictReader((run / "gold" / "work" / "landmarks.csv").open()))
    vis = {v: sum(1 for r in lm if r.get("visibility") == v) for v in ("visible", "occluded", "outside")}
    pre = json.loads((root / "reference" / "prelabel_landmarks.json").read_text())
    missing = [k for k, v in pre["anchors"].items() if not v.get("detected")]
    signed = bool(review.get("reviewed_by") and review.get("reviewed_at") and review.get("state_reference") == "approved")
    tech = all(eq.values()) and not issues
    st = (PENDING if not signed else PASS) if tech else FAIL
    obs = (f"export(corrected)==reference per file {eq}; flags on gold={len(issues)}; landmark visibility counts {vis}; "
           f"anchors without pre-label: {missing}; reviewer sign-off: {review.get('reviewed_by') or 'MISSING'}")
    return _gate("R05", st, "reviewed gold; annotations-only export of the clean task equals the reference; unknown/occluded/outside kept",
                 obs, [str((run / "gold" / "reports").relative_to(root)), "reference/review.yaml"]), {"missing_prelabel": missing}


def _replicas(root: Path, cfg, c, targets) -> dict:
    """Same-media replica tasks (day21-demo-rt-*); created/verified by the live rehearsal's D03 step."""
    from .tasks import verify_task_media, plan_tasks
    plan = {t["name"]: t for t in plan_tasks(cfg, root / "manifests", root / "media")["tasks"]}
    out = {}
    for t in targets:
        rt_name = t["name"].replace("day21-demo-", "day21-demo-rt-", 1)
        found = c.find_tasks(rt_name, t["project_id"])
        if not found or not found[0].get("size"):
            rt = found[0] if found else c.create_task(rt_name, t["project_id"])
            c.upload_data(rt["id"], [Path(f) for f in t["files"]], image_quality=95)
            found = [c.task(rt["id"])]
        rt = found[0]
        if not rt["name"].startswith("day21-demo-rt-"):
            raise RuntimeError("replica outside demo scope")
        verify_task_media(c, rt, plan[t["name"]])
        out[t["type"]] = {**t, "task_id": rt["id"], "name": rt["name"]}
    return out


def _rt_manifest(root: Path, run: Path, state_rt: int) -> Path:
    d = run / "rt_manifest"
    if d.exists():
        shutil.rmtree(d)
    shutil.copytree(root / "manifests", d)
    fm = read_csv(d / "frame_map.csv", FRAME_MAP_COLS)
    for r in fm:
        if not r.get("image_name"):
            r["task_id"] = state_rt
    write_csv(d / "frame_map.csv", FRAME_MAP_COLS, fm)
    (d / "tasks.json").unlink(missing_ok=True)
    return d


def _seed_on_replica(root: Path, cfg, c, reps: dict, out: Path) -> tuple[list, dict]:
    from .cvat_build import LabelIndex, resolve_payload
    from .demo import _snapshot
    snap = _snapshot(root, "review_ready")
    for typ, t in reps.items():
        c.put_annotations("tasks", t["task_id"], resolve_payload(snap[typ], LabelIndex(c.task_labels(t["task_id"]))))
    man = _rt_manifest(root, out, reps["state"]["task_id"])
    issues, summ = _export_norm(c, cfg, root, list(reps.values()), out, man)
    return issues, summ


def r06(root: Path, cfg, c, run: Path, reps: dict) -> tuple[dict, list]:
    q = cfg.get("demo.qc01")
    issues, _ = _seed_on_replica(root, cfg, c, reps, run / "replica_seeded")
    exp = json.loads((root / "expected" / "expected_flags.json").read_text())["before"]
    got = {i.issue_id for i in issues}
    seed = [i for i in issues if i.rule_id == q["rule"] and [i.source_frame_start, i.source_frame_end] == q["true_range_before"]]
    neg = [i for i in issues if i.rule_id.startswith("EVENT") and i.source_frame_end is not None and int(i.source_frame_end) < q["true_range_before"][0] - 5]
    ok = bool(seed) and got == set(exp) and not neg
    return _gate("R06", PASS if ok else FAIL, f"seeded QC-01 found at {q['true_range_before']} ({q['rule']}); similar negative not flagged; flags == expected",
                 f"flags={len(issues)} seed_found={bool(seed)} url={seed[0].review_url if seed else None} expected_match={got == set(exp)} "
                 f"unexpected={sorted(got - set(exp))} missing={sorted(set(exp) - got)} negative_window_flags={len(neg)}",
                 [str((run / 'replica_seeded' / 'reports').relative_to(root)), str((run / 'replica_seeded' / 'exports').relative_to(root))]), sorted(got)


def r07(root: Path, cfg, c, targets) -> dict:
    from .tasks import plan_tasks, verify_task_media
    snap_mtime = (root / "snapshots" / "index.json").stat().st_mtime
    runs = sorted((root / "runs").glob("*-ui-smoke/ui_fix.json"))
    runs = [p for p in runs if p.stat().st_mtime >= snap_mtime]
    if not runs:
        return _gate("R07", PENDING, "QC-01 fixed in the real CVAT UI, re-exported, issue gone, no new issues",
                     "no UI-fix run since the last prepare: run `python scripts/ui_smoke_qc01.py --root <root>` (Playwright) or do it by hand",
                     [], "scripts/ui_smoke_qc01.py --root <root>")
    res = json.loads(runs[-1].read_text())
    plan = {t["name"]: t for t in plan_tasks(cfg, root / "manifests", root / "media")["tasks"]}
    media_ok = True
    for t in targets:
        try:
            verify_task_media(c, c.task(t["task_id"]), plan[t["name"]])
        except Exception:  # noqa: BLE001
            media_ok = False
    ok = res["pass"] and media_ok and res["issues_after"] == res["expected_after"]
    return _gate("R07", PASS if ok else FAIL, "QC-01 fixed in the real CVAT UI at the cued job/frame, saved, re-exported: seed gone, no new flags, media unchanged",
                 f"UI {res['method']}: job {res['job_id']} frame {res['frame']} (shown {res['frame_shown']}), {res['attribute_before']} -> "
                 f"{res['attribute_after']}; events after {res['events_after']}; flags after {len(res['issues_after'])}; media hash unchanged={media_ok}. "
                 "In class the fix is shown (one click at the cued frame, or checkpoint corrected).",
                 [str(runs[-1].relative_to(root)), str(Path(res["screenshot"]).relative_to(root))], "scripts/ui_smoke_qc01.py")


def r08(root: Path, cfg, c, run: Path, reps: dict, first_flags: list) -> dict:
    from .demo import demo_reset, demo_rehearse
    r1 = demo_reset(root, "review_ready", apply=True, log=lambda *_: None, client=c)
    r2 = demo_reset(root, "review_ready", apply=True, log=lambda *_: None, client=c)
    eq = all(x.get("restored_equivalent") for x in r1["tasks"] + r2["tasks"])
    issues, _ = _seed_on_replica(root, cfg, c, reps, run / "replica_rerun")
    stable = sorted(i.issue_id for i in issues) == first_flags
    with _NoExternalNet() as g:
        off = demo_rehearse(root, "offline", log=lambda *_: None)
    off_ok = all(v.get("pass") is True for v in off["gates"].values())
    ok = eq and stable and off_ok and not g.attempts
    return _gate("R08", PASS if ok else FAIL, "reset with backup x2 equivalent; seeded run repeatable; offline fallback with external network blocked",
                 f"reset equivalent={eq} (backups {r1['backup_dir'].split('/')[-1]}, {r2['backup_dir'].split('/')[-1]}); rerun flags identical={stable}; "
                 f"offline rehearsal pass={off_ok} external connection attempts={len(g.attempts)} (in-process guard; localhost allowed)",
                 [str(Path(off["run"]).relative_to(root))])


def r09(root: Path, cfg) -> dict:
    """Show-style demo: the instructor walks through the show deck + cue sheet once on the class machine and signs
    ``show_rehearsal_by`` / ``show_rehearsal_at`` in reference/review.yaml. No live annotation to rehearse."""
    cue = root / "runs" / "LIVE_CUE_SHEET.md"
    nc = cfg.get("demo.not_covered_real") or []
    review = yaml.safe_load((root / "reference" / "review.yaml").read_text()) or {}
    signed = bool(review.get("show_rehearsal_by") and review.get("show_rehearsal_at"))
    st = PASS if signed and cue.exists() and _d04(root) == PASS else PENDING
    return _gate("R09", st, "show rehearsal on the class machine (cue sheet + show deck from scripts/ui_show_check.py); instructor signs review.yaml",
                 f"cue sheet {'present' if cue.exists() else 'MISSING'}; UI show check {_d04(root)}; "
                 f"show_rehearsal_by={review.get('show_rehearsal_by') or 'MISSING'}; NOT_COVERED_REAL: {nc}",
                 ["runs/LIVE_CUE_SHEET.md", "runs/*-ui-show/index.html", "reference/review.yaml"])


def _d04(root: Path) -> str:
    """Show-style demo: D04 = every cued job/frame opens in the real UI (scripts/ui_show_check.py) since the last prepare.
    Hands-on UI steps (draw skeleton, group, visibility, keyframe) are student exploration, not an instructor gate."""
    snap = root / "snapshots" / "index.json"
    runs = sorted((root / "runs").glob("*-ui-show/show.json"))
    runs = [p for p in runs if not snap.exists() or p.stat().st_mtime >= snap.stat().st_mtime]
    if not runs:
        return PENDING
    return PASS if json.loads(runs[-1].read_text()).get("pass") is True else FAIL


def d_gates(root: Path, rep: dict, rgates: dict) -> dict:
    out = {}
    lives = sorted((root / "runs").glob("*-rehearse-live/rehearsal.json"))
    live = json.loads(lives[-1].read_text())["gates"] if lives else {}
    review = yaml.safe_load((root / "reference" / "review.yaml").read_text()) or {}
    out["D01"] = PASS if rgates["R02"]["status"] == PASS and review.get("reviewed_by") else (PENDING if rgates["R02"]["status"] == PASS else FAIL)
    for d, k in (("D02", "D02_isolation"), ("D03", "D03_roundtrip"), ("D06", "D06_qc_live"), ("D07", "D07_reset")):
        out[d] = PASS if live.get(k, {}).get("pass") is True else (BLOCKED if not live else FAIL)
    # D02: students never get accounts on the demo server (each student runs their own CVAT), so the automatic part is the gate.
    out["D04"] = _d04(root)
    pt = rep.get("pytest", {})
    out["D05"] = PASS if pt.get("exit_code") == 0 else (PENDING if pt.get("exit_code") is None else FAIL)
    out["D08"] = rgates["R08"]["status"] if "R08" in rgates else PENDING
    out["D09"] = rgates.get("R09", {}).get("status", PENDING)
    tracked = subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True).stdout
    leak = [l for l in tracked.splitlines() if "instructor_private" in l or l.endswith((".mp4",)) or "acquisition/raw" in l]
    out["D10"] = PASS if not leak else FAIL
    rep["d10_leaks"] = leak[:5]
    return out


# ---------------------------------------------------------------------------- driver
def verify_real(root: Path, apply: bool = False, cfg_path: Path | None = None, log=print) -> dict:
    from .demo import _cfg, _target_tasks, _tasks, demo_reset, now_tag
    root = Path(root).resolve()
    cfg = _cfg(root, cfg_path)
    if cfg.get("demo.media_mode") != "real":
        raise SystemExit("verify-real needs a real-media demo root (demo.media_mode: real)")
    started = datetime.now(timezone.utc)
    run = root / "runs" / f"{now_tag()}-verify-real"
    rep = {"run_id": run.name, "started_at": started.isoformat(timespec="seconds"), "host_os": f"{platform.system()} {platform.release()} {platform.machine()}",
           "mode": "apply" if apply else "dry-run", "acquisition_mode": "http_range_member + approved_local", "clip_id": cfg.get("demo.clip_id")}
    gates: dict[str, dict] = {}
    for fn, args in ((r01, (root, rep)), (r02, (root, cfg))):
        try:
            g = fn(*args)
        except (Exception, AcqBlocked) as e:  # noqa: BLE001
            g = _gate(fn.__name__.upper(), FAIL, "", f"error: {e}")
        gates[g["gate"]] = g
        log(f"{g['gate']}: {g['status']} — {g['observed'][:220]}")
    gates["R03"] = r03(root, rep, run_full_pytest=apply)
    log(f"R03: {gates['R03']['status']} — {gates['R03']['observed'][:220]}")
    try:
        tj = _tasks(root)
    except Exception as e:  # noqa: BLE001
        tj = None
        for gid in ("R04", "R05", "R06", "R07", "R08"):
            gates[gid] = _gate(gid, BLOCKED, "", f"not provisioned: {e}")
    if tj and not apply:
        for gid, what in (("R04", "verify tasks/media/schema, re-provision (no duplicates)"),
                          ("R05", "reset demo -> corrected, export, compare with reference"),
                          ("R06", "seed review_ready on day21-demo-rt-* replicas, export/normalize/check"),
                          ("R07", "read latest scripts/ui_smoke_qc01.py result, verify media unchanged"),
                          ("R08", "reset x2 with backup, repeat R06, offline rehearsal with external network blocked")):
            gates[gid] = _gate(gid, "DRY_RUN", what, f"would run against tasks {[t['task_id'] for t in tj['tasks']]} (allowlist tasks.json)")
            log(f"{gid}: DRY-RUN — would {what}")
    elif tj:
        from .cvat_api import CvatClient
        c = CvatClient()
        targets = _target_tasks(root, tj)
        from .demo import restore_backup
        from .cvat_build import LabelIndex, symbolize_payload
        backup = root / "backups" / f"{now_tag()}-pre-verify-real"
        backup.mkdir(parents=True, exist_ok=True)
        for t in targets:
            (backup / f"task{t['task_id']}_{t['type']}.symbolic.json").write_text(
                json.dumps(symbolize_payload(c.get_annotations("tasks", t["task_id"]), LabelIndex(c.task_labels(t["task_id"])))), encoding="utf-8")
        try:
            gates["R04"] = r04(root, cfg, c, apply)
            log(f"R04: {gates['R04']['status']} — {gates['R04']['observed'][:220]}")
            gates["R05"], extra = r05(root, cfg, c, run, targets)
            rep.update(extra)
            log(f"R05: {gates['R05']['status']} — {gates['R05']['observed'][:220]}")
            reps = _replicas(root, cfg, c, targets)
            rep["replica_tasks"] = {k: v["task_id"] for k, v in reps.items()}
            gates["R06"], first = r06(root, cfg, c, run, reps)
            log(f"R06: {gates['R06']['status']} — {gates['R06']['observed'][:220]}")
            gates["R07"] = r07(root, cfg, c, targets)
            log(f"R07: {gates['R07']['status']} — {gates['R07']['observed'][:220]}")
            gates["R08"] = r08(root, cfg, c, run, reps, first)
            log(f"R08: {gates['R08']['status']} — {gates['R08']['observed'][:220]}")
        except Exception as e:  # noqa: BLE001
            gid = next(g for g in ("R04", "R05", "R06", "R07", "R08") if g not in gates)
            gates[gid] = _gate(gid, FAIL, "", f"error: {type(e).__name__}: {str(e)[:300]}")
            log(f"{gid}: FAIL — {e}")
        finally:
            restore_backup(root, backup, client=c, log=lambda *_: None)
            demo_reset(root, None, apply=True, log=lambda *_: None, client=c)
            log(f"demo tasks restored to the class start checkpoint (pre-run backup {backup.name})")
    gates["R09"] = r09(root, cfg)
    rep["gates"] = gates
    rep["d_gates"] = d_gates(root, rep, gates) if apply else {}
    states = [g["status"] for g in gates.values()] + list(rep["d_gates"].values())
    if not apply:
        status = "DRY_RUN_OK" if all(s in (PASS, "DRY_RUN", PENDING) for s in states) else "BLOCKED"
    elif any(s == FAIL for s in states):
        status = "FAIL"
    elif any(s == BLOCKED for s in states):
        status = "BLOCKED"
    elif any(s == PENDING for s in states):
        status = PENDING
    else:
        status = "LIVE_READY"
    rep["status"] = status
    rep["offline_ready"] = (root / "offline" / "exports" / "before").exists()
    rep["limitations"] = [
        "Reference (state intervals, MediaPipe landmark pre-labels) is an agent draft until reference/review.yaml is signed (R05).",
        "Clip anchor real-vid01_f00288.png (head turned while placing the phone) has no pre-label: reviewer annotates it live.",
        "State-track face boxes are pre-labels interpolated between attribute keyframes; boxes are not graded.",
        "Drive&Act licence is research-only; classroom display approved by the instructor in session, confirm institutional policy.",
        "VinUni stills: source fps unknown, so the VinUni sequences are used only as calibration stills (no temporal claims).",
        "NOT_COVERED_REAL: " + ", ".join(cfg.get("demo.not_covered_real") or []),
        "Show-style demo: no live annotation by the instructor; hands-on UI work is student exploration. Show rehearsal is signed in reference/review.yaml (R09); students use their own CVAT, so D02 is the automatic isolation check only.",
        "Only macOS tested; Windows/Linux not run.",
    ]
    rep["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = root / "reports" / "real_validation.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    if apply or not out.exists():
        out.write_text(json.dumps(rep, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        write_md(root, rep)
    else:
        (run / "real_validation.dry_run.json").parent.mkdir(parents=True, exist_ok=True)
        (run / "real_validation.dry_run.json").write_text(json.dumps(rep, indent=2, default=str) + "\n", encoding="utf-8")
    log(f"verify-real ({rep['mode']}): {status} — {out if apply else run}")
    return rep


def write_md(root: Path, rep: dict) -> Path:
    L = [f"# REAL_DEMO_VALIDATION — {rep['status']}", "",
         f"run `{rep['run_id']}` · {rep['started_at']} → {rep['finished_at']} · {rep['host_os']} · mode {rep['mode']}",
         f"git {rep.get('git_commit', '')[:12]}{' (dirty)' if rep.get('git_dirty') else ''} · versions {json.dumps(rep.get('versions', {}))}", "",
         "## Sources", "", "| source_file_id | licence | bytes | downloaded | mode | sha256 |", "|---|---|---|---|---|---|"]
    for s in rep.get("sources", []):
        L.append(f"| {s['source_file_id']} | {s['license']} | {s['bytes']} | {s['bytes_downloaded']} | {s['mode']} | {s['sha256'][:16]}… |")
    L += [f"", f"Local approved files imported: {rep.get('sources_local_files', 0)} · total HTTP bytes downloaded: {rep.get('download_bytes_total', 0)}", "",
          "## Gates R01–R09", "", "| gate | status | expected | observed | evidence |", "|---|---|---|---|---|"]
    for g in rep["gates"].values():
        L.append(f"| {g['gate']} | **{g['status']}** | {g['expected']} | {g['observed'].replace('|', '/')} | {', '.join(map(str, g['evidence']))} |")
    if rep.get("d_gates"):
        L += ["", "## Gates D01–D10 (roll-up)", "", "| gate | status |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(rep["d_gates"].items())]
    L += ["", "## Limitations", ""] + [f"- {x}" for x in rep["limitations"]]
    L += ["", "Flags vs errors: flags are checker output; only adjudicated flags (expected/adjudication.yaml) count as confirmed errors.", ""]
    p = root / "REAL_DEMO_VALIDATION.md"
    p.write_text("\n".join(L), encoding="utf-8")
    return p
