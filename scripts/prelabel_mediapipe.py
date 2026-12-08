"""Optional local pre-labelling for the REAL instructor demo (plan v1.2 §3.4.4: MediaPipe optional, every point reviewed).

Runs in any env that has ``mediapipe`` (legacy ``solutions.face_mesh``), ``opencv`` and ``numpy``. No network, no dms_lab
import (so it works in a minimal env). Input: the JSON written by ``demo prepare`` (reference/prelabel_request.json).
Outputs:
  prelabel_landmarks.json  50 lmk50 points per clip anchor (mapping 478 -> 50 learned from course GT), all marked
                           ``visible`` / reason ``none`` — the reviewer MUST set occluded/outside (hand, phone, pose).
  prelabel_boxes.json      face box per task frame for the state track (gaps filled by the caller with nearest box).

Usage:  python scripts/prelabel_mediapipe.py ../instructor_private/demo/reference/prelabel_request.json
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

import cv2
import mediapipe as mp
import numpy as np


def rotate(img, how):
    if how == "ccw":
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    if how == "cw":
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    return img


def unrotate(u, v, w0, h0, how):
    """Point (u, v) in the rotated image -> (x, y) in the original image (continuous CVAT coordinates)."""
    if how == "ccw":   # R[i, j] = C[j, W-1-i]  =>  x = W - v, y = u
        return w0 - v, u
    if how == "cw":    # R[i, j] = C[H-1-j, i]  =>  x = v, y = H - u
        return v, h0 - u
    return u, v


def main(req_path: str) -> int:
    req = json.load(open(req_path))
    mapping = {int(k): int(v) for k, v in json.load(open(req["mapping"]))["mapping"].items()}
    fm = mp.solutions.face_mesh.FaceMesh(static_image_mode=True, max_num_faces=1, refine_landmarks=True, min_detection_confidence=0.3)
    clahe = cv2.createCLAHE(2.0, (8, 8))
    cap = cv2.VideoCapture(req["clip"])
    anchors = {v: k for k, v in req["anchors"].items()}
    boxes, lms = {}, {}
    prev_box = None
    for f in range(int(req["n_frames"])):
        ok, img = cap.read()
        if not ok:
            break
        h0, w0 = img.shape[:2]
        # search window: around the previous face box (stabilises detection), else whole frame
        if prev_box is not None:
            x0, y0, x1, y1 = prev_box
            cx, cy, s = (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0) * 1.6
            wx0, wy0 = int(max(0, cx - s)), int(max(0, cy - s))
            wx1, wy1 = int(min(w0, cx + s)), int(min(h0, cy + s))
        else:
            wx0, wy0, wx1, wy1 = 0, 0, w0, h0
        crop = img[wy0:wy1, wx0:wx1]
        r = rotate(crop, req.get("rotate"))
        g = cv2.cvtColor(clahe.apply(cv2.cvtColor(r, cv2.COLOR_BGR2GRAY)), cv2.COLOR_GRAY2RGB)
        res = fm.process(g)
        if not res.multi_face_landmarks:
            if f in anchors:
                lms[anchors[f]] = {"task_frame": f, "detected": False}
            continue
        hr, wr = r.shape[:2]
        P = []
        for p in res.multi_face_landmarks[0].landmark:
            x, y = unrotate(p.x * wr, p.y * hr, crop.shape[1], crop.shape[0], req.get("rotate"))
            P.append((x + wx0, y + wy0))
        P = np.array(P)
        x0, y0 = P.min(axis=0)
        x1, y1 = P.max(axis=0)
        box = [round(float(max(0, x0)), 2), round(float(max(0, y0)), 2), round(float(min(w0, x1)), 2), round(float(min(h0, y1)), 2)]
        boxes[f] = box
        prev_box = box
        if f in anchors:
            pts = {}
            for pid, j in mapping.items():
                x, y = float(P[j][0]), float(P[j][1])
                inside = 0 <= x <= w0 and 0 <= y <= h0
                pts[pid] = [round(x, 2), round(y, 2), "visible" if inside else "outside", "none" if inside else "out_of_image"]
            lms[anchors[f]] = {"task_frame": f, "detected": True, "box": box, "points": pts}
    meta = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tool": f"mediapipe {mp.__version__} face_mesh",
            "status": "PRELABEL_NOT_REVIEWED", "clip_id": req["clip_id"]}
    json.dump({**meta, "anchors": lms}, open(req["out_landmarks"], "w"), indent=1)
    json.dump({**meta, "boxes": boxes, "detected_frames": len(boxes), "n_frames": int(req["n_frames"])}, open(req["out_boxes"], "w"))
    det = sum(1 for a in lms.values() if a["detected"])
    print(f"face boxes on {len(boxes)}/{req['n_frames']} frames; anchors detected {det}/{len(anchors)} -> {req['out_landmarks']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
