"""Media probing: hash, ffprobe CFR / frame count / PTS. No network."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def have_ffmpeg() -> dict:
    return {"ffmpeg": shutil.which("ffmpeg"), "ffprobe": shutil.which("ffprobe")}


def probe_video(p: Path) -> dict:
    """Return width/height/frame_count/fps and a CFR verdict computed from per-frame PTS (not avg_frame_rate)."""
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe not found")
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams", "-show_entries",
           "frame=pts,best_effort_timestamp,pkt_dts", "-show_frames", "-of", "json", str(p)]
    out = json.loads(subprocess.run(cmd, capture_output=True, check=True, text=True).stdout)
    st = out["streams"][0]
    tb = Fraction(st.get("time_base", "1/1"))
    pts = []
    for fr in out.get("frames", []):
        v = fr.get("pts", fr.get("best_effort_timestamp"))
        if v is not None:
            pts.append(int(v))
    deltas = sorted({b - a for a, b in zip(pts, pts[1:])})
    r_rate = Fraction(st.get("r_frame_rate", "0/1"))
    cfr = len(deltas) == 1 and r_rate > 0 and Fraction(deltas[0]) * tb == 1 / r_rate
    return {"width": int(st["width"]), "height": int(st["height"]), "frame_count": len(pts), "r_frame_rate": str(r_rate),
            "avg_frame_rate": st.get("avg_frame_rate"), "time_base": str(tb), "pts_deltas": deltas[:5], "cfr": cfr,
            "codec": st.get("codec_name"), "pts_ms": [float(x * tb * 1000) for x in pts]}
