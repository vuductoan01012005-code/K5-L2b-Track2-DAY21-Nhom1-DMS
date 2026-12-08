"""Test helpers: synthetic coordinates/events only (no faces), written as CVAT-style XML."""
from __future__ import annotations

import copy
import csv
from pathlib import Path

from dms_lab.config import load_config
from dms_lab.cvat_build import SymbolicIndex, build_landmark_shapes
from dms_lab.cvat_labels import skeleton_labels, state_labels
from dms_lab.cvat_xml import images_xml, video_xml
from dms_lab.manifests import ASSIGN_COLS, CLIPS_COLS, FRAME_MAP_COLS, write_csv
import json

from dms_lab.truth import FrameTruth
from dms_lab.timeutil import fmt_ms, pts_ms

CFG = load_config()
BOX = [200.0, 100.0, 440.0, 400.0]
BASE_STATE = {"eye_left": "open", "eye_right": "open", "eye": "open", "mouth": "closed", "head": "front", "gaze": "road",
              "review_reason": "none", "can_review": "false", "yawn_event": "false", "eyes_closed_event": "false", "phone_event": "false"}


def write_manifest(d: Path, clips: dict[str, int], anchors: dict[str, list[int]] | None = None, *, fps=(30, 1),
                   permission="perm-test", task_ids: dict[str, int] | None = None, assignments: list[dict] | None = None) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    rows, fmap = [], []
    for cid, n in clips.items():
        rows.append({"clip_id": cid, "source_id": "fixture", "source_uri": "fixture://none", "license_id": "CC0-synthetic",
                     "permission_ref": permission, "subject_id": "synthetic", "session_id": "s1", "camera_id": "c1",
                     "modality": "synthetic_rgb", "width": 640, "height": 480, "fps_num": fps[0], "fps_den": fps[1], "frame_count": n,
                     "sha256": "", "scenario_tags": "fixture", "source_start_pts": 0, "source_end_pts": n - 1, "guideline_version": "dms-lab-v1.1"})
        for i in range(n):
            fmap.append({"clip_id": cid, "task_id": (task_ids or {}).get(cid, ""), "task_frame": i, "source_frame": i,
                         "pts_ms": fmt_ms(pts_ms(i, *fps)), "end_pts_ms": fmt_ms(pts_ms(i + 1, *fps)), "image_name": "", "anchor": 0, "is_duplicate": 0})
    k = 0
    for cid, frames in (anchors or {}).items():
        for f in frames:
            fmap.append({"clip_id": cid, "task_id": "", "task_frame": k, "source_frame": f, "pts_ms": fmt_ms(pts_ms(f, *fps)),
                         "end_pts_ms": fmt_ms(pts_ms(f + 1, *fps)), "image_name": f"{cid}_f{f:05d}.png", "anchor": 1, "is_duplicate": 0})
            k += 1
    write_csv(d / "clips.csv", CLIPS_COLS, rows)
    write_csv(d / "frame_map.csv", FRAME_MAP_COLS, fmap)
    if assignments:
        write_csv(d / "assignments.csv", ASSIGN_COLS, assignments)
    return d


def states(n: int, **segments) -> list[dict | None]:
    """states(n) -> list of per-frame dicts. Use apply(seq, a, b, **kv) to edit."""
    return [dict(BASE_STATE) for _ in range(n)]


def apply(seq: list, a: int, b: int, **kv) -> list:
    for i in range(a, b + 1):
        if kv.get("outside"):
            seq[i] = None
        else:
            seq[i] = {**(seq[i] or BASE_STATE), **kv}
    return seq


def track_payload(seq: list[dict | None], *, driver_id="drv-x", role="driver", keyframe_all=False) -> dict:
    shapes, prev = [], "INIT"
    last = None
    for f, st in enumerate(seq):
        if st == prev and not keyframe_all:
            continue
        if st is None:
            attrs = [{"spec_id": f"face_state/{k}", "value": v} for k, v in (last or BASE_STATE).items()]
            shapes.append({"type": "rectangle", "frame": f, "points": BOX, "outside": True, "attributes": attrs})
        else:
            shapes.append({"type": "rectangle", "frame": f, "points": BOX, "outside": False,
                           "attributes": [{"spec_id": f"face_state/{k}", "value": v} for k, v in st.items()]})
            last = st
        prev = st
    return {"label_id": "face_state", "frame": shapes[0]["frame"], "group": 0,
            "attributes": [{"spec_id": "face_state/role", "value": role}, {"spec_id": "face_state/driver_id", "value": driver_id}],
            "shapes": shapes}


def write_video(d: Path, clip: str, seq: list, *, tracks=None, name=None, **kw) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    payload = {"tracks": tracks if tracks is not None else [track_payload(seq)], "shapes": []}
    p = d / f"{name or 'day21-g00-state-' + clip}.xml"
    p.write_text(video_xml(payload, task_id=kw.pop("task_id", 7), name=name or f"day21-g00-state-{clip}", size=kw.pop("size", len(seq)), **kw),
                 encoding="utf-8")
    return p


_FACES = json.loads((Path(__file__).parent / "data" / "face_truths.json").read_text(encoding="utf-8"))["faces"]


def face_truth(**ov):
    """Reference face (coordinates only) for one of the prepared variants: face_truth(), face_truth(dx=150), face_truth(mask=True)."""
    key = ",".join(f"{k}={v}" for k, v in sorted(ov.items()))
    if key not in _FACES:
        raise KeyError(f"no reference face for {key!r}; available: {sorted(_FACES)}")
    return FrameTruth.from_json(_FACES[key])


def landmark_shapes(frame_idx: int, truth=None, *, group=1, face_uid="f1", role="driver", skip=(), override=None) -> list[dict]:
    idx = SymbolicIndex(skeleton_labels(CFG))
    return build_landmark_shapes(frame_idx, truth or face_truth(), CFG, idx, group=group, face_uid=face_uid, role=role,
                                 skip_skeletons=skip, point_override=override)


def write_images(d: Path, shapes: list[dict], names: list[str], fname="day21-g00-landmark-images.xml") -> Path:
    d.mkdir(parents=True, exist_ok=True)
    p = d / fname
    p.write_text(images_xml({"shapes": shapes, "tracks": []}, task_id=8, name="day21-g00-landmark-images", frame_names=names), encoding="utf-8")
    return p


def read_csv(p: Path) -> list[dict]:
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run(tmp: Path, exports: Path, manifest: Path, cfg=None):
    from dms_lab.base_checks import run_checks
    from dms_lab.normalize import run_normalize
    cfg = cfg or CFG
    res = run_normalize(exports, tmp / "work", cfg, manifest_dir=manifest)
    issues, ctx = run_checks(tmp / "work", cfg)
    return res, issues


def rules(issues, rule=None, sev=None):
    return [i for i in issues if (rule is None or i.rule_id == rule) and (sev is None or i.severity == sev)]
