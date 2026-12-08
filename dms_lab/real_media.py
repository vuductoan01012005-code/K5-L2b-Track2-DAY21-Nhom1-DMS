"""Real-media inspection and clip building for the instructor demo (plan v1.2 §3.4.4). Local only, no network.

- ``inspect_media``: ffprobe every acquired video (per-frame PTS -> CFR verdict), full decode check, contact sheets,
  image-sequence inventory, and *candidate* intervals from source activity labels (never gold).
- ``build_clip``: cut a CFR clip by decoded frame index with ffmpeg (no interpolation, audio removed), then verify the
  mapping ``task_frame -> source_frame`` by pixels against an independent sequential OpenCV decode of the source.
  Source fps must be verified CFR; a 25->30 resample is refused here (pick a native 30 fps source or record a blocker).
"""
from __future__ import annotations

import csv
import io
import json
import shutil
import subprocess
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import yaml

from .acquire import acq_dir, load_approved, read_manifest
from .media import probe_video, sha256_file

VIDEO_EXT = {".mp4", ".avi", ".mkv", ".mov"}
IMAGE_EXT = {".jpg", ".jpeg", ".png"}


class MediaError(Exception):
    pass


def decode_check(p: Path) -> dict:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:v:0", "-f", "null", "-"], capture_output=True, text=True)
    errs = [l for l in r.stderr.splitlines() if l.strip()]
    return {"ok": r.returncode == 0 and not errs, "errors": errs[:5]}


def contact_sheet(p: Path, out: Path, n: int = 12, start: int = 0, end: int | None = None, rotate: str | None = None) -> Path:
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(str(p))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    end = total - 1 if end is None else end
    tiles = []
    for k in range(n):
        f = start + round(k * (end - start) / max(n - 1, 1))
        cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        ok, im = cap.read()
        if not ok:
            continue
        if rotate == "ccw":
            im = cv2.rotate(im, cv2.ROTATE_90_COUNTERCLOCKWISE)
        im = cv2.resize(im, (256, int(256 * im.shape[0] / im.shape[1])))
        cv2.putText(im, str(f), (4, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 1)
        tiles.append(im)
    cap.release()
    if not tiles:
        raise MediaError(f"{p.name}: no decodable frames for preview")
    h = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, h - t.shape[0], 0, 0, cv2.BORDER_CONSTANT) for t in tiles]
    while len(tiles) % 4:
        tiles.append(tiles[0] * 0)
    rows = [np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), np.vstack(rows))
    return out


def _activity_candidates(zip_path: Path, wanted: dict[str, str]) -> list[dict]:
    """Drive&Act midlevel annotations -> merged intervals per annotation id. ``wanted``: file_id -> source_file_id."""
    out = []
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.endswith("a_column_driver/midlevel.chunks_90.csv")]
        if not names:
            return out
        merged: dict = defaultdict(lambda: [10 ** 12, -1, ""])
        with z.open(names[0]) as f:
            for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
                if r["file_id"] not in wanted:
                    continue
                m = merged[(r["file_id"], r["annotation_id"])]
                m[0], m[1], m[2] = min(m[0], int(r["frame_start"])), max(m[1], int(r["frame_end"])), r["activity"]
    hint = {"interacting_with_phone": "phone_event candidate (confirm gaze=phone frame by frame)",
            "talking_on_phone": "similar NEGATIVE candidate: phone at ear, gaze usually not on phone",
            "putting_on_sunglasses": "occlusion candidate", "looking_or_moving_around (e.g. searching)": "gaze/head candidate"}
    for (fid, _), (s, e, act) in sorted(merged.items(), key=lambda kv: (kv[0][0], kv[1][0])):
        if act in hint:
            out.append({"source_file_id": wanted[fid], "source_start_frame": s, "source_end_frame": e, "source_label": act,
                        "frames": e - s, "note": hint[act], "status": "candidate_only"})
    return out


def inspect_media(root: Path, log=print, previews: bool = True) -> dict:
    root = Path(root)
    rows = read_manifest(root)
    if not rows:
        raise MediaError("no acquired media: run `demo acquire` first")
    approved = load_approved(root)
    inv = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "videos": [], "image_sequences": [],
           "candidates": [], "blockers": []}
    seqs: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        p = root / r["private_path"]
        ext = p.suffix.lower()
        if ext in VIDEO_EXT:
            pr = probe_video(p)
            dc = decode_check(p)
            v = {"source_file_id": r["source_file_id"], "source_id": r["source_id"], "sha256": r["sha256"],
                 "width": pr["width"], "height": pr["height"], "frame_count": pr["frame_count"], "r_frame_rate": pr["r_frame_rate"],
                 "cfr": pr["cfr"], "duration_s": round(pr["frame_count"] / float(Fraction(pr["r_frame_rate"])), 3) if pr["cfr"] else None,
                 "decode_ok": dc["ok"], "decode_errors": dc["errors"], "codec": pr["codec"]}
            if not dc["ok"]:
                inv["blockers"].append(f"BLOCKED_MEDIA: {r['source_file_id']} decode errors")
            if not pr["cfr"]:
                inv["blockers"].append(f"BLOCKED_MEDIA: {r['source_file_id']} is not CFR by PTS")
            if previews:
                v["preview"] = str(contact_sheet(p, acq_dir(root) / "previews" / (Path(r["source_file_id"]).stem + ".jpg")).relative_to(root))
            inv["videos"].append(v)
            log(f"video {r['source_file_id']}: {pr['width']}x{pr['height']} {pr['frame_count']} frames r={pr['r_frame_rate']} "
                f"CFR={pr['cfr']} decode_ok={dc['ok']}")
        elif ext in IMAGE_EXT:
            seqs[str(Path(r["source_file_id"]).parent)].append(r)
    for sid, rs in sorted(seqs.items()):
        if sid.endswith("_sample"):
            continue  # duplicate subset of the full sequence
        from PIL import Image
        with Image.open(root / rs[0]["private_path"]) as im:
            size = im.size
        src_id = rs[0]["source_id"]
        fps = (approved.get(src_id) or {}).get("fps")
        inv["image_sequences"].append({"sequence_id": sid, "source_id": src_id, "frames": len(rs), "size": list(size),
                                       "fps": fps or "unknown",
                                       "temporal_use": "ok" if fps else "BLOCKED_MEDIA (source fps unknown: landmark / calibration only)"})
        log(f"image sequence {sid}: {len(rs)} frames {size[0]}x{size[1]} fps={fps or 'unknown'}")
    # candidates from activity labels (Drive&Act)
    acts = [r for r in rows if r["source_file_id"].endswith("activities_3s.zip")]
    if acts:
        wanted = {}
        for v in inv["videos"]:
            if v["source_id"] == "driveact":
                parts = Path(v["source_file_id"]).parts  # driveact/a_column_driver/vpX/run.ids_5.mp4
                wanted["/".join(parts[2:]).rsplit(".mp4", 1)[0]] = v["source_file_id"]
        inv["candidates"] = _activity_candidates(root / acts[0]["private_path"], wanted)
        cp = acq_dir(root) / "candidates.csv"
        with cp.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(inv["candidates"][0]) if inv["candidates"] else ["status"])
            w.writeheader()
            w.writerows(inv["candidates"])
        log(f"{len(inv['candidates'])} candidate interval(s) from source activity labels -> {cp.relative_to(root)} (candidates only)")
    out = acq_dir(root) / "media_inventory.json"
    out.write_text(json.dumps(inv, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"wrote {out}")
    return inv


# ---------------------------------------------------------------------------- clip building
def build_clip(src: Path, start: int, end: int, out: Path, fps_num: int = 30, fps_den: int = 1, crf: int = 14) -> dict:
    """Frames ``start..end`` (inclusive, decoded index) of a verified-CFR source -> CFR mp4 without audio."""
    pr = probe_video(src)
    if not pr["cfr"]:
        raise MediaError(f"{src.name}: source is not CFR by PTS; refusing (needs explicit resample mapping)")
    if Fraction(pr["r_frame_rate"]) != Fraction(fps_num, fps_den):
        raise MediaError(f"{src.name}: source {pr['r_frame_rate']} fps != {fps_num}/{fps_den}; resampling is not done "
                         "silently — choose a native-rate source or record a blocker")
    if not (0 <= start <= end < pr["frame_count"]):
        raise MediaError(f"range {start}..{end} outside source 0..{pr['frame_count'] - 1}")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.mp4")
    vf = f"select='between(n\\,{start}\\,{end})',setpts=N/({fps_num}/{fps_den})/TB"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", vf, "-an", "-sn", "-dn", "-map_metadata", "-1",
                    "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p",
                    "-r", f"{fps_num}/{fps_den}", "-fps_mode", "cfr", str(tmp)], check=True)
    shutil.move(tmp, out)
    po = probe_video(out)
    n = end - start + 1
    if not po["cfr"] or po["frame_count"] != n or Fraction(po["r_frame_rate"]) != Fraction(fps_num, fps_den):
        raise MediaError(f"built clip not CFR {fps_num}/{fps_den} with {n} frames: {po['frame_count']} frames r={po['r_frame_rate']}")
    src_pts = pr["pts_ms"]
    return {"clip": str(out), "sha256": sha256_file(out), "frames": n, "width": po["width"], "height": po["height"],
            "source_sha256": sha256_file(src), "source_frames": pr["frame_count"], "source_rate": pr["r_frame_rate"],
            "source_start_frame": start, "source_end_frame": end,
            "source_start_pts_ms": round(src_pts[start], 3), "source_end_pts_ms": round(src_pts[end], 3)}


def verify_mapping(src: Path, clip: Path, start: int, samples: list[int], max_mad: float = 4.0) -> dict:
    """Independent check: sequential OpenCV decode of the source vs the clip at sample task frames.

    PASS when every sample matches its mapped source frame (mean abs diff <= max_mad) and, where the neighbouring source
    frames differ visibly, the mapped frame is the closest of {k-1, k, k+1} (proves no off-by-one)."""
    import cv2
    import numpy as np
    want = {start + k + d for k in samples for d in (-1, 0, 1)}
    cap = cv2.VideoCapture(str(src))
    got: dict[int, np.ndarray] = {}
    i, last = 0, max(want)
    while i <= last:
        ok, im = cap.read()
        if not ok:
            break
        if i in want:
            got[i] = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32)
        i += 1
    cap.release()
    capc = cv2.VideoCapture(str(clip))
    clipf: dict[int, np.ndarray] = {}
    j, lastk = 0, max(samples)
    while j <= lastk:
        ok, im = capc.read()
        if not ok:
            break
        if j in samples:
            clipf[j] = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32)
        j += 1
    capc.release()
    rows, ok_all = [], True
    for k in samples:
        c = clipf.get(k)
        if c is None or (start + k) not in got:
            rows.append({"task_frame": k, "ok": False, "reason": "frame not decodable"})
            ok_all = False
            continue
        d = {dd: float(np.abs(c - got[start + k + dd]).mean()) for dd in (-1, 0, 1) if (start + k + dd) in got}
        nearest = min(d, key=d.get)
        moving = any(abs(d[x] - d[0]) > 0.5 for x in d if x != 0)
        ok = d[0] <= max_mad and (nearest == 0 or not moving)
        ok_all &= ok
        rows.append({"task_frame": k, "source_frame": start + k, "mad": round(d[0], 3),
                     "mad_prev": round(d.get(-1, -1), 3), "mad_next": round(d.get(1, -1), 3), "ok": ok})
    return {"ok": ok_all, "max_mad": max_mad, "samples": rows}


def copy_still(src: Path, dest: Path) -> dict:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists() or sha256_file(dest) != sha256_file(src):
        shutil.copy2(src, dest)
    h = sha256_file(dest)
    if h != sha256_file(src):
        raise MediaError(f"still {dest.name}: bytes differ from source")
    return {"image": dest.name, "sha256": h}


def load_selection(root: Path) -> dict:
    p = acq_dir(root) / "selection.yaml"
    if not p.exists():
        raise MediaError(f"missing {p}")
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
