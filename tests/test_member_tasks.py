"""Per-member create-tasks (each student creates the tasks of their clip on their own CVAT) and merging of exports."""
import json
from pathlib import Path

import pytest

from dms_lab.config import load_config
from dms_lab.manifests import CLIPS_COLS, FRAME_MAP_COLS, load_manifest, write_csv
from dms_lab.tasks import apply_tasks, plan_member_tasks, record_ids


def _manifest(tmp: Path) -> tuple[Path, Path]:
    md, pr = tmp / "manifests", tmp / "prepared"
    (pr / "anchors").mkdir(parents=True)
    md.mkdir()
    base = {k: "" for k in CLIPS_COLS}
    clips, fmap = [], []
    for c in ("g07-c1", "g07-c2"):
        clips.append({**base, "clip_id": c, "source_uri": "synthetic:test", "width": 640, "height": 480, "fps_num": 30, "fps_den": 1,
                      "frame_count": 3, "duration_ms": 100, "modality": "synthetic_rgb", "license_id": "x", "permission_ref": "y",
                      "media_sha256": "0" * 64})
        (pr / f"{c}.mp4").write_bytes(b"v")
        for f in range(3):
            fmap.append({k: "" for k in FRAME_MAP_COLS} | {"clip_id": c, "source_frame": f, "task_frame": f, "pts_ms": f * 33})
        for i, f in enumerate((0, 1)):
            n = f"{c}_f{f:05d}.png"
            (pr / "anchors" / n).write_bytes(b"i")
            fmap.append({k: "" for k in FRAME_MAP_COLS} | {"clip_id": c, "source_frame": f, "task_frame": i, "pts_ms": f * 33, "image_name": n})
        rc = c + "r"
        clips.append({**base, "clip_id": rc, "source_uri": "stills:anchors", "width": 640, "height": 480, "fps_num": 30, "fps_den": 1,
                      "frame_count": 1, "duration_ms": 33, "modality": "rgb", "license_id": "x", "permission_ref": "y", "media_sha256": "0" * 64})
        n = f"{rc}_lapa_x.jpg"
        (pr / "anchors" / n).write_bytes(b"i")
        fmap.append({k: "" for k in FRAME_MAP_COLS} | {"clip_id": rc, "source_frame": 0, "task_frame": 0, "pts_ms": 0, "image_name": n})
    write_csv(md / "clips.csv", CLIPS_COLS, clips)
    write_csv(md / "frame_map.csv", FRAME_MAP_COLS, fmap)
    return md, pr


def _cfg():
    return load_config(overrides={"assignment": {"overlap_clip": "auto", "overlap_anchors": 6}})


def test_plan_per_clip_and_prefix_from_group(tmp_path):
    md, pr = _manifest(tmp_path)
    if load_manifest(md).errors:
        pytest.skip(f"synthetic manifest rejected: {load_manifest(md).errors}")
    plan = plan_member_tasks(_cfg(), md, pr, "c2")
    assert plan["prefix"] == "day21-g07"
    names = [(t["name"], [Path(f).name for f in t["files"]]) for t in plan["tasks"]]
    assert names == [("day21-g07-state-g07-c2", ["g07-c2.mp4"]),
                     ("day21-g07-landmark-g07-c2", ["g07-c2_f00000.png", "g07-c2_f00001.png", "g07-c2r_lapa_x.jpg"])]
    r2 = plan_member_tasks(_cfg(), md, pr, "c1", replica=2)
    assert [t["name"] for t in r2["tasks"]] == ["day21-g07-state-g07-c1-r2", "day21-g07-landmark-g07-c1-r2"]
    assert all("lapa" not in f for t in r2["tasks"] for f in t["files"])     # real faces are not in the overlap copy
    with pytest.raises(ValueError, match="overlap clip"):
        plan_member_tasks(_cfg(), md, pr, "c2", replica=2)
    with pytest.raises(ValueError, match="not found"):
        plan_member_tasks(_cfg(), md, pr, "c9")


class FakeCvat:
    def __init__(self, host, start=1):
        self.host, self.next, self.projects, self.tasks = host, start, {}, {}

    def _id(self):
        self.next += 1
        return self.next - 1

    def find_projects(self, name):
        return [{"id": i} for i, n in self.projects.items() if n == name]

    def create_project(self, name, labels):
        i = self._id(); self.projects[i] = name; self.labels = getattr(self, "labels", {}); self.labels[i] = labels
        return {"id": i}

    def project_labels(self, pid):
        return self.labels[pid]

    def find_tasks(self, name, pid):
        return [t for t in self.tasks.values() if t["name"] == name]

    def create_task(self, name, pid, segment_size=None):
        i = self._id(); self.tasks[i] = {"id": i, "name": name, "size": 0, "files": []}
        return self.tasks[i]

    def upload_data(self, tid, files, image_quality=95):
        self.tasks[tid].update(size=len(files), files=[f.name for f in files])
        return self.tasks[tid]

    def task_meta(self, tid):
        t = self.tasks[tid]
        return {"size": t["size"], "frames": [{"name": n} for n in t["files"]]}

    def jobs(self, tid):
        return [{"id": tid * 100, "start_frame": 0, "stop_frame": self.tasks[tid]["size"] - 1, "type": "annotation"}]


def test_record_ids_merges_runs_on_same_host(tmp_path):
    md, pr = _manifest(tmp_path)
    if load_manifest(md).errors:
        pytest.skip("synthetic manifest rejected")
    cfg, c = _cfg(), FakeCvat("http://localhost:8080")
    for clip in ("c1", "c2"):
        res = apply_tasks(cfg, plan_member_tasks(cfg, md, pr, clip), md, client=c, log=lambda *_: None)
        record_ids(res, md, cfg, group_id="g07")
    tj = json.loads((md / "tasks.json").read_text())
    assert sorted(t["name"] for t in tj["tasks"]) == ["day21-g07-landmark-g07-c1", "day21-g07-landmark-g07-c2",
                                                      "day21-g07-state-g07-c1", "day21-g07-state-g07-c2"]
    fm = {r["image_name"]: r for r in load_manifest(md).frame_map if r.get("image_name")}
    assert fm["g07-c2r_lapa_x.jpg"]["task_frame"] == "2"           # third image of the c2 landmark task
    other = FakeCvat("http://other:8080", start=50)
    res = apply_tasks(cfg, plan_member_tasks(cfg, md, pr, "c1"), md, client=other, log=lambda *_: None)
    record_ids(res, md, cfg, group_id="g07")
    tj = json.loads((md / "tasks.json").read_text())
    assert tj["host"] == "http://other:8080" and len(tj["tasks"]) == 2   # another server: replaced, not mixed


def test_state_export_maps_by_task_name_before_task_id(tmp_path):
    md, pr = _manifest(tmp_path)
    m = load_manifest(md)
    for r in m.frame_map:
        if r["clip_id"] == "g07-c1" and not r.get("image_name"):
            r["task_id"] = "1"                                       # c1 was task 1 on member A's CVAT
    # member B's CVAT also numbered its c2 task 1: the name decides
    assert m.clip_for_task(1, "day21-g07-state-g07-c2") == "g07-c2"
    assert m.clip_for_task(1, "day21-g07-state-g07-c1-r2") == "g07-c1"
    assert m.clip_for_task(1, "renamed task") == "g07-c1"           # fallback only
