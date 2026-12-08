"""Demo package: offline fixtures produce exactly the expected flags (D05/D08 support)."""
import json
import os

import pytest

from dms_lab.base_checks import run_checks
from dms_lab.config import REPO_ROOT, load_config
from dms_lab.normalize import run_normalize

DEMO = REPO_ROOT / "demo"


@pytest.mark.parametrize("sub", ["before", "after"])
def test_offline_expected_flags(tmp_path, sub):
    cfg = load_config(DEMO / "config" / "demo.yaml")
    run_normalize(DEMO / "offline" / "exports" / sub, tmp_path, cfg, manifest_dir=DEMO / "manifests")
    issues, _ = run_checks(tmp_path, cfg)
    exp = json.loads((DEMO / "expected" / "expected_flags.json").read_text())[sub]
    assert {i.issue_id for i in issues} == set(exp)


def test_qc01_present_before_absent_after():
    exp = json.loads((DEMO / "expected" / "expected_flags.json").read_text())
    b = [v for v in exp["before"].values() if v["rule_id"] == "EVENT_DURATION" and v["severity"] == "error"]
    assert b and b[0]["frames"] == [150, 164]
    assert not [v for v in exp["after"].values() if v["severity"] == "error"]


@pytest.mark.skipif(os.environ.get("DMS_LIVE") != "1", reason="live CVAT test: set DMS_LIVE=1 (needs provisioned demo)")
def test_live_rehearse():
    from dms_lab.demo import demo_rehearse
    r = demo_rehearse(DEMO, "live")
    assert all(g["pass"] in (True, "manual") for g in r["gates"].values())


def test_show_style_start_checkpoint_default_and_validation():
    from dms_lab.demo import DemoError, start_checkpoint

    class C:
        def __init__(self, v):
            self.v = v

        def get(self, k):
            return self.v if k == "demo.class_start_checkpoint" else None

    assert start_checkpoint(C(None)) == "review_ready"
    assert start_checkpoint(C("prepared")) == "prepared"
    with pytest.raises(DemoError):
        start_checkpoint(C("live"))


def test_d04_follows_latest_ui_show_run(tmp_path):
    import json as _json
    from dms_lab.real_validation import _d04
    assert _d04(tmp_path) == "PENDING_MANUAL"
    run = tmp_path / "runs" / "20990101T000000Z-ui-show"
    run.mkdir(parents=True)
    (run / "show.json").write_text(_json.dumps({"pass": True}))
    assert _d04(tmp_path) == "PASS"
    (run / "show.json").write_text(_json.dumps({"pass": False}))
    assert _d04(tmp_path) == "FAIL"


def test_private_demo_root_paths_default_to_root(tmp_path):
    root = tmp_path / "instructor_private" / "demo"
    (root / "config").mkdir(parents=True)
    (root / "DEMO_ROOT").write_text("")
    (root / "config" / "demo.yaml").write_text(f"extends: {REPO_ROOT / 'config' / 'lab.yaml'}\ndemo:\n  clip_id: x\n")
    cfg = load_config(root / "config" / "demo.yaml")
    assert cfg.get("paths.manifests") == str(root / "manifests")
    assert cfg.get("paths.prepared") == str(root / "media")
