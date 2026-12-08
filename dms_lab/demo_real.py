"""Real-media instructor demo (plan v1.2 §3.4.4 / §9.1.6). Same root layout as the synthetic demo, so preflight /
provision / reset / rehearse / compare work unchanged with ``--root ../instructor_private/demo``.

Inputs (all private, under the demo root):
  acquisition/download_manifest.csv  sources, hashes, licences (written by ``demo acquire``)
  acquisition/selection.yaml         clip window + anchors + calibration stills, with reasons
  reference/state_reference.yaml     per-interval states (agent/reviewer draft; events derived by the v1.1 rules)
  reference/prelabel_landmarks.json  clip-anchor landmarks (scripts/prelabel_mediapipe.py; review required)
  reference/prelabel_boxes.json      per-frame face boxes for the state track (pre-label)
  reference/review.yaml              reviewer sign-off (R05)
Calibration stills come with course GT (CVAT 1.1 XML) and keep their own manifest rows (clip ``cal-real``).
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

from .acquire import approval, load_approved, read_manifest
from .base_checks import run_checks
from .cvat_build import SymbolicIndex, build_landmark_shapes, build_state_track
from .cvat_labels import skeleton_labels, state_labels
from .cvat_xml import images_xml, video_xml
from .manifests import CLIPS_COLS, FRAME_MAP_COLS, load_manifest, read_csv, write_csv
from .media import sha256_file
from .normalize import run_normalize
from .prepare import anchor_name, prepare
from .real_media import MediaError, build_clip, copy_still, load_selection, verify_mapping
from .report import write_json
from .truth import FrameTruth
from .timeutil import fmt_ms, pts_ms

STILLS_CLIP = "cal-real"
SOURCE_MAP_COLS = ["clip_id", "task_frame", "image_name", "source_file_id", "source_frame", "source_pts_ms", "is_duplicate",
                   "sha256", "verified_by_pixels"]


class RealDemoError(Exception):
    pass


def _sym_payload_hash(obj) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ---------------------------------------------------------------------------- reference loading
def load_states(root: Path, cfg, n: int) -> list[dict]:
    ref = yaml.safe_load((root / "reference" / "state_reference.yaml").read_text(encoding="utf-8"))
    if int(ref["n_frames"]) != n:
        raise RealDemoError(f"state_reference n_frames={ref['n_frames']} but clip has {n} frames — re-review after re-selection")
    base = {**cfg.taxonomy["defaults"], **(ref.get("defaults") or {})}
    for k in list(base):
        if k in cfg.taxonomy["event_fields"]:
            base.pop(k)  # events are derived from evidence, never copied from a draft
    states = [dict(base) for _ in range(n)]
    for iv in ref.get("intervals") or []:
        a, b = iv["frames"]
        for f in range(int(a), int(b) + 1):
            states[f].update({k: str(v) for k, v in iv["set"].items()})
    allowed = cfg.taxonomy["state_fields"]
    for f, st in enumerate(states):
        for k, v in st.items():
            if k in allowed and v not in allowed[k]:
                raise RealDemoError(f"state_reference frame {f}: {k}={v} not in schema {allowed[k]}")
    return states


def gt_landmarks(xml_path: Path, image_name: str, cfg) -> tuple[dict, tuple]:
    """Course GT (CVAT for images 1.1, lmk50) -> {pid: (x, y, visibility, reason)}, face box."""
    root = ET.parse(xml_path).getroot()
    im = next((i for i in root.iter("image") if i.get("name") == image_name), None)
    if im is None:
        raise RealDemoError(f"{image_name} not in GT {xml_path.name} (GT exists only for every 5th frame)")
    pts, box = {}, None
    for b in im.findall("box"):
        if b.get("label") == cfg.taxonomy["face_label"]:
            box = tuple(float(b.get(k)) for k in ("xtl", "ytl", "xbr", "ybr"))
    glasses = "glass" in image_name and "no_glass" not in image_name
    for sk in im.findall("skeleton"):
        name = sk.get("label")
        for p in sk.findall("points"):
            pid = int(p.get("label"))
            x, y = (float(v) for v in p.get("points").split(","))
            vis = "outside" if p.get("outside") == "1" else ("occluded" if p.get("occluded") == "1" else "visible")
            reason = "none"
            if vis != "visible":
                reason = "glasses" if glasses and name in ("mattrai", "matphai") else "pose"
            pts[pid] = (x, y, vis, reason)
    missing = sorted(set(cfg.all_point_ids) - set(pts))
    if missing or box is None:
        raise RealDemoError(f"GT for {image_name}: missing points {missing[:5]} or face box")
    return pts, box


def prelabel_landmarks(root: Path, cfg) -> dict:
    p = root / "reference" / "prelabel_landmarks.json"
    if not p.exists():
        return {}
    d = json.loads(p.read_text())
    out = {}
    for name, a in d["anchors"].items():
        if not a.get("detected"):
            continue
        out[name] = ({int(k): tuple(v) for k, v in a["points"].items()}, tuple(a["box"]))
    return out


def prelabel_boxes(root: Path, n: int) -> list[tuple]:
    p = root / "reference" / "prelabel_boxes.json"
    if not p.exists():
        raise RealDemoError("BLOCKED_REFERENCE: reference/prelabel_boxes.json missing — run scripts/prelabel_mediapipe.py")
    d = {int(k): tuple(v) for k, v in json.loads(p.read_text())["boxes"].items()}
    if not d:
        raise RealDemoError("prelabel_boxes.json has no boxes")
    keys = sorted(d)
    out = []
    for f in range(n):
        k = min(keys, key=lambda x: abs(x - f))  # nearest detected box (hold)
        out.append(d[k])
    return out


# ---------------------------------------------------------------------------- prepare
def real_prepare(root: Path, cfg, log=print) -> dict:
    root = Path(root)
    sel = load_selection(root)
    c = sel["clip"]
    cid = c["clip_id"]
    if cid != cfg.get("demo.clip_id"):
        raise RealDemoError(f"selection clip_id {cid} != demo.clip_id {cfg.get('demo.clip_id')}")
    acq = {r["source_file_id"]: r for r in read_manifest(root)}
    approved = load_approved(root)
    if c["source_file_id"] not in acq:
        raise RealDemoError(f"BLOCKED_MEDIA: {c['source_file_id']} not acquired (download_manifest.csv)")
    srow = acq[c["source_file_id"]]
    for act in ("derive", "annotate", "local_cvat"):
        approval(approved, srow["source_id"], act)
    src = root / srow["private_path"]
    if sha256_file(src) != srow["sha256"]:
        raise RealDemoError(f"BLOCKED_MEDIA: {src.name} hash differs from download_manifest — refusing modified media")
    s0, s1 = int(c["source_start_frame"]), int(c["source_end_frame"])
    n = s1 - s0 + 1
    lo, hi = cfg.get("media.min_duration_s") * cfg.fps_num // cfg.fps_den, cfg.get("media.max_duration_s") * cfg.fps_num // cfg.fps_den
    if not (lo <= n <= hi):
        raise RealDemoError(f"clip has {n} frames; demo needs {lo}..{hi} (12-20 s at CFR30)")
    anchors_src = sorted(int(x) for x in c["anchors_source_frames"])
    anchors_t = [a - s0 for a in anchors_src]
    if any(not (0 <= a < n) for a in anchors_t):
        raise RealDemoError("anchor outside clip window")
    derived = root / "acquisition" / "derived" / f"{cid}.mp4"
    meta_p = derived.with_suffix(".mapping.json")
    meta = json.loads(meta_p.read_text()) if meta_p.exists() else {}
    fresh = (derived.exists() and meta.get("source_sha256") == srow["sha256"] and meta.get("source_start_frame") == s0
             and meta.get("source_end_frame") == s1 and meta.get("sha256") == sha256_file(derived) and meta.get("mapping", {}).get("ok"))
    if not fresh:
        log(f"build clip {cid}: {c['source_file_id']} frames {s0}..{s1} -> {derived.name}")
        meta = build_clip(src, s0, s1, derived)
        samples = sorted({0, 1, n // 2, n - 2, n - 1, *anchors_t})
        meta["mapping"] = verify_mapping(src, derived, s0, samples)
        meta_p.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    else:
        log(f"clip {cid}: up to date ({meta['sha256'][:12]}), mapping verified on {len(meta['mapping']['samples'])} samples")
    if not meta["mapping"]["ok"]:
        raise RealDemoError(f"BAD_FRAME_MAP: pixel check failed — see {meta_p}")
    # ---- stills (calibration)
    stills = []
    for cal in sel.get("calibration") or []:
        r = acq.get(cal["source_file_id"])
        if not r:
            raise RealDemoError(f"BLOCKED_MEDIA: calibration {cal['source_file_id']} not acquired")
        approval(approved, r["source_id"], "annotate")
        src_img = root / r["private_path"]
        orig = Path(cal["source_file_id"]).name
        frame_no = int(orig.rsplit("_", 1)[-1].split(".")[0])
        name = f"{STILLS_CLIP}_{cal['case'].lower()}_{Path(orig).stem}{Path(orig).suffix.lower()}"
        info = copy_still(src_img, root / "media" / "anchors" / name)
        stills.append({**cal, "image_name": name, "source_frame": frame_no, "sha256": info["sha256"], "orig_name": orig,
                       "license": r["license"], "permission_ref": r["permission_ref"], "src_path": src_img})
    from PIL import Image
    st_size = Image.open(stills[0]["src_path"]).size if stills else (0, 0)
    # ---- manifests
    man = root / "manifests"
    clips = [{"clip_id": cid, "source_id": srow["source_id"], "source_uri": str(derived), "license_id": srow["license"],
              "permission_ref": srow["permission_ref"], "subject_id": c.get("subject_id", ""), "session_id": c.get("session_id", ""),
              "camera_id": c.get("camera_id", ""), "modality": c.get("modality", "nir"), "width": meta["width"], "height": meta["height"],
              "fps_num": cfg.fps_num, "fps_den": cfg.fps_den, "frame_count": n, "sha256": meta["sha256"],
              "scenario_tags": c.get("scenario_tags", ""), "source_start_pts": 0, "source_end_pts": n - 1,
              "guideline_version": cfg.guideline_version}]
    if stills:
        clips.append({"clip_id": STILLS_CLIP, "source_id": "vinuni_local", "source_uri": "stills:media/anchors",
                      "license_id": stills[0]["license"], "permission_ref": stills[0]["permission_ref"], "subject_id": "vinuni-tunm",
                      "session_id": "260701", "camera_id": "cabin-nir", "modality": "nir", "width": st_size[0], "height": st_size[1],
                      "fps_num": 0, "fps_den": 1, "frame_count": len(stills),
                      "sha256": "stills:" + _sym_payload_hash(sorted(s["sha256"] for s in stills)),
                      "scenario_tags": "calibration_only;" + ";".join(s["case"] for s in stills), "source_start_pts": "",
                      "source_end_pts": "", "guideline_version": cfg.guideline_version})
    write_csv(man / "clips.csv", CLIPS_COLS, clips)
    fmap = []
    for a in anchors_t:
        fmap.append({"clip_id": cid, "task_id": "", "task_frame": "", "source_frame": a, "pts_ms": fmt_ms(pts_ms(a, cfg.fps_num, cfg.fps_den)),
                     "end_pts_ms": fmt_ms(pts_ms(a + 1, cfg.fps_num, cfg.fps_den)), "image_name": anchor_name(cid, a), "anchor": 1,
                     "is_duplicate": 0})
    for s in stills:
        fmap.append({"clip_id": STILLS_CLIP, "task_id": "", "task_frame": "", "source_frame": s["source_frame"], "pts_ms": "",
                     "end_pts_ms": "", "image_name": s["image_name"], "anchor": 1, "is_duplicate": 0})
    write_csv(man / "frame_map.csv", FRAME_MAP_COLS, fmap)
    summ = prepare(man / "clips.csv", root / "media", cfg, seed=21, log=log)
    if summ["manifest_errors"]:
        raise RealDemoError("manifest errors: " + "; ".join(summ["manifest_errors"]))
    verified = {s["task_frame"] for s in meta["mapping"]["samples"] if s.get("ok")}
    smap = [{"clip_id": cid, "task_frame": i, "image_name": "", "source_file_id": c["source_file_id"], "source_frame": s0 + i,
             "source_pts_ms": round((s0 + i) * 1000 * cfg.fps_den / cfg.fps_num, 3), "is_duplicate": 0, "sha256": "",
             "verified_by_pixels": int(i in verified)} for i in range(n)]
    smap += [{"clip_id": STILLS_CLIP, "task_frame": "", "image_name": s["image_name"], "source_file_id": s["source_file_id"],
              "source_frame": s["source_frame"], "source_pts_ms": "", "is_duplicate": 0, "sha256": s["sha256"], "verified_by_pixels": 1}
             for s in stills]
    write_csv(man / "source_map.csv", SOURCE_MAP_COLS, smap)
    # ---- reference -> truths
    states = load_states(root, cfg, n)
    if not (root / "reference" / "prelabel_boxes.json").exists():
        req = prelabel_request(root, cfg)
        raise RealDemoError(f"BLOCKED_REFERENCE: no pre-labels yet. Wrote {req}. Run (env with mediapipe, offline):\n"
                            f"  python scripts/prelabel_mediapipe.py {req}\nthen re-run demo prepare.")
    boxes = prelabel_boxes(root, n)
    truths = [FrameTruth(frame=i, visible=True, states=states[i], landmarks={}, box=boxes[i]) for i in range(n)]
    pre = prelabel_landmarks(root, cfg)
    lm_order = sorted((r for r in read_csv(man / "frame_map.csv", FRAME_MAP_COLS) if r.get("image_name")),
                      key=lambda r: (r["clip_id"], int(r["source_frame"])))  # == plan_tasks order == task frame order
    anchor_truth: dict[str, FrameTruth | None] = {}
    missing = []
    for r in lm_order:
        name = r["image_name"]
        if r["clip_id"] == STILLS_CLIP:
            s = next(x for x in stills if x["image_name"] == name)
            pts, box = gt_landmarks(root / acq[s["gt"]]["private_path"], s["orig_name"], cfg)
            anchor_truth[name] = FrameTruth(frame=-1, visible=True, states=None, landmarks=pts, box=box)
        elif name in pre:
            pts, box = pre[name]
            anchor_truth[name] = FrameTruth(frame=int(r["source_frame"]), visible=True, states=None, landmarks=pts, box=box)
        else:
            anchor_truth[name] = None
            missing.append(name)
    if missing:
        log(f"note: no pre-label for {len(missing)} clip anchor(s) {missing} — left unlabelled (BLOCKED_REFERENCE for those)")
    snaps = build_real_snapshots(root, cfg, truths, [r["image_name"] for r in lm_order], anchor_truth)
    names = [r["image_name"] for r in lm_order]
    write_real_offline(root, cfg, snaps, names, n)
    exp = expected_flags(root, cfg)
    write_overlays_real(root, cfg, anchor_truth)
    log(f"real demo prepare: clip {cid} {n} frames (source {s0}..{s1}), {len(anchors_t)} clip anchors + {len(stills)} stills, "
        f"expected flags before={len(exp['before'])} after={len(exp['after'])}")
    return {"anchors": names, "expected_before": len(exp["before"]), "expected_after": len(exp["after"]), "media": summ,
            "mapping_ok": meta["mapping"]["ok"]}


def build_real_snapshots(root: Path, cfg, truths: list, names: list[str], anchor_truth: dict) -> dict:
    cid, drv, uid = cfg.get("demo.clip_id"), cfg.get("demo.driver_id"), cfg.get("demo.face_uid")
    s_idx, l_idx = SymbolicIndex(state_labels(cfg)), SymbolicIndex(skeleton_labels(cfg))
    q = cfg.get("demo.qc01")
    attr = q["field"]
    b0, b1 = q["true_range_before"]
    a0, a1 = q["true_range_after"]
    cal01 = cfg.get("demo.calibration")["CAL-01"]
    live = cfg.get("demo.live_cluster")

    def landmarks(skip_live: bool, only_cal01: bool = False):
        shapes = []
        for idx, name in enumerate(names):
            t = anchor_truth.get(name)
            if t is None or (only_cal01 and name != cal01):
                continue
            skip = (live,) if (skip_live and name == cal01) else ()
            shapes += build_landmark_shapes(idx, t, cfg, l_idx, group=1, face_uid=uid, skip_skeletons=skip)
        return {"shapes": shapes, "tracks": []}

    gold = build_state_track(truths, cfg, s_idx, driver_id=drv)
    review = build_state_track(truths, cfg, s_idx, driver_id=drv, attr_override={f: {attr: "false"} for f in range(b1 + 1, a1 + 1)})
    prepared = build_state_track(truths, cfg, s_idx, driver_id=drv, attr_override={f: {attr: "false"} for f in range(a0, a1 + 1)})
    snaps = {"blank": {"state": {"shapes": [], "tracks": []}, "landmark": landmarks(True, only_cal01=True)},
             "prepared": {"state": {"shapes": [], "tracks": [prepared]}, "landmark": landmarks(False)},
             "review_ready": {"state": {"shapes": [], "tracks": [review]}, "landmark": landmarks(False)},
             "corrected": {"state": {"shapes": [], "tracks": [gold]}, "landmark": landmarks(False)}}
    index = {"clip_id": cid, "guideline_version": cfg.guideline_version, "created_by": "dms_lab demo prepare (real media)",
             "format": "symbolic CVAT raw annotations (names, not server IDs)", "media_mode": "real", "checkpoints": {}}
    for cp, d in snaps.items():
        cp_dir = root / "snapshots" / cp
        cp_dir.mkdir(parents=True, exist_ok=True)
        for task, payload in d.items():
            (cp_dir / f"{task}.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        index["checkpoints"][cp] = {t: _sym_payload_hash(p) for t, p in d.items()}
    index["schema_sha256"] = {"taxonomy": sha256_file(cfg.resolve(cfg.raw["taxonomy"])), "skeleton": sha256_file(cfg.resolve(cfg.raw["skeleton"]))}
    index["manifest_sha256"] = sha256_file(root / "manifests" / "clips.csv")
    index["reference_sha256"] = {p.name: sha256_file(p) for p in sorted((root / "reference").glob("*")) if p.is_file()}
    write_json(root / "snapshots" / "index.json", index)
    return snaps


def write_real_offline(root: Path, cfg, snaps: dict, names: list[str], n: int) -> None:
    from PIL import Image
    cid = cfg.get("demo.clip_id")
    pre = cfg.get("cvat.prefix")
    sizes = []
    for nm in names:
        with Image.open(root / "media" / "anchors" / nm) as im:
            sizes.append(im.size)
    for cp, sub in (("review_ready", "before"), ("corrected", "after")):
        d = root / "offline" / "exports" / sub
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("*.xml"):
            old.unlink()
        (d / f"{pre}-state-{cid}.xml").write_text(
            video_xml(snaps[cp]["state"], task_id=9101, name=f"{pre}-state-{cid}", size=n, segments=[(91010, 0, n - 1)]), encoding="utf-8")
        (d / f"{pre}-landmark-images.xml").write_text(
            images_xml(snaps[cp]["landmark"], task_id=9102, name=f"{pre}-landmark-images", frame_names=names,
                       segments=[(91020, 0, len(names) - 1)], sizes=sizes), encoding="utf-8")
    (root / "offline" / "README.md").write_text(
        "# Offline fallback (fixture written from the real-media snapshots)\n\nXML here is written by `dms_lab.cvat_xml` from the "
        "snapshots of the REAL clip, not exported by CVAT (`<synthetic_fixture>true</synthetic_fixture>` in `<meta>`). Use it only "
        "to show normalize -> check -> compare without a server; it is not evidence of a live round-trip.\n", encoding="utf-8")


def expected_flags(root: Path, cfg) -> dict:
    man = root / "manifests"
    exp = {}
    for sub in ("before", "after"):
        work = root / "runs" / "_expected" / sub
        run_normalize(root / "offline" / "exports" / sub, work, cfg, manifest_dir=man)
        issues, _ = run_checks(work, cfg)
        exp[sub] = dict(sorted({i.issue_id: {"rule_id": i.rule_id, "severity": i.severity, "clip_id": i.clip_id,
                                             "frames": [i.source_frame_start, i.source_frame_end], "field": i.field,
                                             "observed": i.observed} for i in issues}.items()))
    write_json(root / "expected" / "expected_flags.json", {"note": "computed by demo prepare on offline fixtures of the real clip; same engine as live",
                                                           "before": exp["before"], "after": exp["after"]})
    return exp


def write_overlays_real(root: Path, cfg, anchor_truth: dict) -> list[Path]:
    """ID overlays for the calibration stills (local only, never committed)."""
    import cv2
    out = []
    od = root / "media" / "overlays"
    od.mkdir(parents=True, exist_ok=True)
    for case, name in (cfg.get("demo.calibration") or {}).items():
        t = anchor_truth.get(name)
        img = cv2.imread(str(root / "media" / "anchors" / name))
        if t is None or img is None:
            continue
        x0, y0, x1, y1 = (int(v) for v in t.box)
        pad = 20
        x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
        crop = img[y0:y1 + pad, x0:x1 + pad]
        s = 900 / max(crop.shape[:2])
        big = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
        for sk in cfg.skeletons.values():
            P = {pid: (int((t.landmarks[pid][0] - x0) * s), int((t.landmarks[pid][1] - y0) * s)) for pid in sk.ids}
            for i, j in sk.edges:
                cv2.line(big, P[i], P[j], (0, 220, 255), 1, cv2.LINE_AA)
            for pid in sk.ids:
                vis = t.landmarks[pid][2]
                col = (0, 200, 0) if vis == "visible" else ((0, 140, 255) if vis == "occluded" else (0, 0, 255))
                cv2.circle(big, P[pid], 3, col, -1, cv2.LINE_AA)
                cv2.putText(big, str(pid), (P[pid][0] + 3, P[pid][1] - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 1, cv2.LINE_AA)
        p = od / f"{case}_ids.png"
        cv2.imwrite(str(p), big)
        out.append(p)
    return out


def prelabel_request(root: Path, cfg) -> Path:
    """JSON contract for scripts/prelabel_mediapipe.py (runs in an env that has mediapipe; no network)."""
    sel = load_selection(root)
    c = sel["clip"]
    s0 = int(c["source_start_frame"])
    derived = root / "acquisition" / "derived" / f"{c['clip_id']}.mp4"
    req = {"clip": str(derived), "clip_id": c["clip_id"], "n_frames": int(c["source_end_frame"]) - s0 + 1,
           "anchors": {anchor_name(c["clip_id"], a - s0): a - s0 for a in c["anchors_source_frames"]},
           "rotate": c.get("rotate_preview"), "mapping": str(root.parent / "models" / "mp478_to_lmk50.json"),
           "out_landmarks": str(root / "reference" / "prelabel_landmarks.json"),
           "out_boxes": str(root / "reference" / "prelabel_boxes.json"), "box_every": 1}
    p = root / "reference" / "prelabel_request.json"
    p.write_text(json.dumps(req, indent=2) + "\n", encoding="utf-8")
    return p
