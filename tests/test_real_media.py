"""Real-media clip building (plan v1.2 R02): exact frame window, pixel-verified mapping, refusal of non-30 fps,
corrupt files and streams without PTS. Uses tiny generated videos (no real media in the repo)."""
from __future__ import annotations

import shutil
import subprocess

import cv2
import numpy as np
import pytest

from dms_lab.media import probe_video
from dms_lab.real_media import MediaError, build_clip, decode_check, verify_mapping

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg required")


def _make(path, n=60, fps=30, ext_args=()):
    frames = path.parent / f"{path.stem}_frames"
    frames.mkdir(exist_ok=True)
    rng = np.random.default_rng(0)
    for i in range(n):
        img = (rng.random((96, 128)) * 60).astype(np.uint8)
        cv2.putText(img, str(i), (10, 70), cv2.FONT_HERSHEY_SIMPLEX, 2, 255, 4)
        cv2.rectangle(img, (2 * i % 120, 5), (2 * i % 120 + 6, 15), 200, -1)  # moving marker
        cv2.imwrite(str(frames / f"{i:04d}.png"), img)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(fps), "-i", str(frames / "%04d.png"), "-c:v", "libx264",
                    "-crf", "10", "-pix_fmt", "yuv420p", *ext_args, str(path)], check=True)
    return path


def test_build_clip_exact_window_and_mapping(tmp_path):
    src = _make(tmp_path / "src.mp4")
    meta = build_clip(src, 10, 39, tmp_path / "clip.mp4")
    pr = probe_video(tmp_path / "clip.mp4")
    assert meta["frames"] == 30 and pr["frame_count"] == 30 and pr["cfr"] and pr["r_frame_rate"] == "30"
    assert verify_mapping(src, tmp_path / "clip.mp4", 10, [0, 1, 15, 28, 29])["ok"]


def test_off_by_one_mapping_detected(tmp_path):
    src = _make(tmp_path / "src.mp4")
    build_clip(src, 10, 39, tmp_path / "clip.mp4")
    res = verify_mapping(src, tmp_path / "clip.mp4", 11, [1, 15, 28])
    assert not res["ok"]


def test_non_30fps_source_refused_not_resampled(tmp_path):
    src = _make(tmp_path / "src25.mp4", fps=25)
    with pytest.raises(MediaError, match="resampling is not done"):
        build_clip(src, 0, 29, tmp_path / "clip.mp4")


def test_range_outside_source_refused(tmp_path):
    src = _make(tmp_path / "src.mp4", n=40)
    with pytest.raises(MediaError, match="outside source"):
        build_clip(src, 20, 60, tmp_path / "clip.mp4")


def test_corrupt_file_fails_decode_check(tmp_path):
    src = _make(tmp_path / "src.mp4")
    data = src.read_bytes()
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(data[: len(data) // 2])
    res = None
    try:
        res = decode_check(bad)
    except Exception:  # noqa: BLE001
        res = {"ok": False}
    assert not res["ok"]


def test_stream_without_container_pts_is_refused(tmp_path):
    src = _make(tmp_path / "raw.h264", ext_args=("-f", "h264"))
    pr = probe_video(src)
    if pr["cfr"]:
        pytest.skip("this ffprobe synthesises PTS for raw H.264")
    with pytest.raises(MediaError, match="not CFR"):
        build_clip(src, 0, 9, tmp_path / "clip.mp4")
