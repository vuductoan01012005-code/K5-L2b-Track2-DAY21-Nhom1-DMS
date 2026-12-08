"""prepare: verify media (copy, never modify), extract anchor frames, write frame_map video rows. Idempotent; never overwrites raw."""
from __future__ import annotations

import json
import random
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

from .config import LabConfig
from .manifests import FRAME_MAP_COLS, load_manifest, read_csv, CLIPS_COLS, write_csv
from .media import probe_video, sha256_file
from .timeutil import fmt_ms, pts_ms


def select_anchors(n_frames: int, k: int, seed: int, clip_id: str) -> list[int]:
    """Stratified by time: one random frame per equal bin (reproducible from seed + clip id)."""
    rng = random.Random(f"{seed}:{clip_id}")
    edges = [round(i * n_frames / k) for i in range(k + 1)]
    return [rng.randrange(edges[i], max(edges[i] + 1, edges[i + 1])) for i in range(k)]


def anchor_name(clip_id: str, frame: int) -> str:
    return f"{clip_id}_f{frame:05d}.png"


def prepare(manifest_csv: Path, out_dir: Path, cfg: LabConfig, seed: int, anchors_per_clip: int = 12, log=print) -> dict:
    manifest_dir = manifest_csv.parent
    clips = read_csv(manifest_csv, CLIPS_COLS)
    fmap_p = manifest_dir / "frame_map.csv"
    fmap = read_csv(fmap_p, FRAME_MAP_COLS) if fmap_p.exists() else []
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {"clips": {}, "seed": seed}
    fps_num, fps_den = cfg.fps_num, cfg.fps_den
    new_rows = [r for r in fmap if r.get("image_name")]  # keep anchor rows (may carry task ids)
    for c in clips:
        cid = c["clip_id"]
        if c["source_uri"].startswith("stills:"):
            continue  # calibration still images (landmark task only): copied by the caller, no video
        mp4 = out_dir / f"{cid}.mp4"
        anchors = sorted(int(r["source_frame"]) for r in new_rows if r["clip_id"] == cid)
        sidecar = out_dir / f"{cid}.prepared.json"
        if c["source_uri"].startswith("synth:"):
            raise ValueError(f"clip {cid}: source {c['source_uri']} is a synthetic recipe; synthetic media is rendered by the "
                             "course team. Use the mp4 shipped in your group package (data/prepared/).")
        src = Path(c["source_uri"])
        src = src if src.is_absolute() else (manifest_dir / src)
        if not src.exists():
            raise FileNotFoundError(f"clip {cid}: media {c['source_uri']} not found (place approved media under data/raw/)")
        h = sha256_file(src)
        if c["sha256"] and c["sha256"] != h:
            raise ValueError(f"clip {cid}: sha256 mismatch — refuse to use modified media")
        if not mp4.exists() or sha256_file(mp4) != h:
            shutil.copy2(src, mp4)  # copy, never touch raw
        src_hash = h
        for a in anchors:
            png = out_dir / "anchors" / anchor_name(cid, a)
            if not png.exists():
                png.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(mp4), "-vf", f"select=eq(n\\,{a})",
                                "-vframes", "1", str(png)], check=True)
        pr = probe_video(mp4)
        ok = pr["cfr"] and pr["frame_count"] == int(c["frame_count"]) and Fraction(pr["r_frame_rate"]) == Fraction(fps_num, fps_den)
        mp4_sha = sha256_file(mp4)
        sidecar.write_text(json.dumps({"clip_id": cid, "mp4_sha256": mp4_sha, "timeline_sha256": src_hash.split(":", 1)[-1],
                                       "probe": {k: v for k, v in pr.items() if k != "pts_ms"}, "cfr_ok": ok}, indent=2))
        if not ok:
            raise ValueError(f"clip {cid}: not CFR {fps_num}/{fps_den} with {c['frame_count']} frames: {({k: pr[k] for k in ('frame_count', 'r_frame_rate', 'cfr')})}")
        # video rows: task_frame == source offset (whole prepared clip uploaded, step 1)
        start = int(c.get("source_start_pts") or 0)
        task_ids = {r["task_id"] for r in fmap if r["clip_id"] == cid and not r.get("image_name") and r.get("task_id")}
        tid = task_ids.pop() if len(task_ids) == 1 else ""
        for i in range(int(c["frame_count"])):
            new_rows.append({"clip_id": cid, "task_id": tid, "task_frame": i, "source_frame": start + i,
                             "pts_ms": fmt_ms(pts_ms(i, fps_num, fps_den)), "end_pts_ms": fmt_ms(pts_ms(i + 1, fps_num, fps_den)),
                             "image_name": "", "anchor": 0, "is_duplicate": 0})
        summary["clips"][cid] = {"mp4": str(mp4), "mp4_sha256": mp4_sha, "frames": pr["frame_count"], "cfr": ok, "anchors": anchors}
    # anchors: if none defined for a clip, choose stratified by seed
    for c in clips:
        cid = c["clip_id"]
        if c["source_uri"].startswith("stills:"):
            continue
        if not any(r["clip_id"] == cid and r.get("image_name") for r in new_rows):
            picks = select_anchors(int(c["frame_count"]), anchors_per_clip, seed, cid)
            log(f"{cid}: no anchors in manifest -> stratified selection seed={seed}: {picks}")
            for a in picks:
                new_rows.append({"clip_id": cid, "task_id": "", "task_frame": "", "source_frame": a,
                                 "pts_ms": fmt_ms(pts_ms(a, fps_num, fps_den)), "end_pts_ms": fmt_ms(pts_ms(a + 1, fps_num, fps_den)),
                                 "image_name": anchor_name(cid, a), "anchor": 1, "is_duplicate": 0})
            summary["clips"][cid]["anchors"] = picks
            mp4 = out_dir / f"{cid}.mp4"
            for a in picks:
                png = out_dir / "anchors" / anchor_name(cid, a)
                if not png.exists():
                    png.parent.mkdir(parents=True, exist_ok=True)
                    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(mp4), "-vf", f"select=eq(n\\,{a})",
                                    "-vframes", "1", str(png)], check=True)
    vid = sorted((r for r in new_rows if not r.get("image_name")), key=lambda r: (r["clip_id"], int(r["task_frame"])))
    anc = [r for r in new_rows if r.get("image_name")]
    anc.sort(key=lambda r: (str(r.get("task_frame") or "") == "", int(r["task_frame"]) if str(r.get("task_frame") or "").isdigit() else 0, r["clip_id"], int(r["source_frame"])))
    write_csv(fmap_p, FRAME_MAP_COLS, vid + anc)
    man = load_manifest(manifest_dir)
    summary["manifest_errors"] = man.errors
    return summary
