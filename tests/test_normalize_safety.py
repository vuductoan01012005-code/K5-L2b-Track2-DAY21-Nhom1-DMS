"""T16, T17, T24 + state rules units (T25 synthetic round-trip lives in the coach repo hidden tests)."""
import io
import json
import zipfile

import pytest

from helpers import BASE_STATE, CFG, apply, read_csv, rules, run, states, write_manifest, write_video

from dms_lab.config import load_config
from dms_lab.cvat_adapter import ExportError, load_exports
from dms_lab.manifests import ManifestError, load_manifest
from dms_lab.normalize import run_normalize
from dms_lab.schema import aggregate_eye


def test_T16_job_start_gt_0_maps_by_assignment(tmp_path):
    s = states(60)
    man = write_manifest(tmp_path / "man", {"c1": 60}, assignments=[
        {"group_id": "g00", "clip_id": "c1", "task_type": "state", "task_id": 7, "job_id": 71, "annotator_id": "", "replica": 1, "manifest_version": "x"},
        {"group_id": "g00", "clip_id": "c1", "task_type": "state", "task_id": 7, "job_id": 72, "annotator_id": "", "replica": 1, "manifest_version": "x"}])
    write_video(tmp_path / "exp", "c1", s, name="job71", job=(71, 0, 34), segments=[(71, 0, 34)])
    write_video(tmp_path / "exp", "c1", s, name="job72", job=(72, 30, 59), segments=[(72, 30, 59)])
    res, issues = run(tmp_path, tmp_path / "exp", man)
    assert not res.blocked and len(res.states) == 60 and all(r["visible_track"] == 1 for r in res.states)
    assert issues == []


def test_T16_missing_job_coverage_is_blocker(tmp_path):
    man = write_manifest(tmp_path / "man", {"c1": 60}, assignments=[
        {"group_id": "g00", "clip_id": "c1", "task_type": "state", "task_id": 7, "job_id": 72, "annotator_id": "", "replica": 1, "manifest_version": "x"}])
    write_video(tmp_path / "exp", "c1", states(60), name="job72", job=(72, 30, 59), segments=[(72, 30, 59)])
    res, issues = run(tmp_path, tmp_path / "exp", man)
    cov = rules(issues, "EXPORT_COVERAGE", "blocker")
    assert res.blocked and cov and (cov[0].source_frame_start, cov[0].source_frame_end) == (0, 29)


def test_T16_deleted_frame_unknown_not_forward_filled(tmp_path):
    man = write_manifest(tmp_path / "man", {"c1": 40})
    s = apply(states(40), 0, 39, mouth="talk")
    write_video(tmp_path / "exp", "c1", s, drop_frames={12})
    res, issues = run(tmp_path, tmp_path / "exp", man)
    rows = read_csv(tmp_path / "work" / "states.csv")
    assert rows[12]["obs"] == "deleted" and rows[12]["mouth"] == "unknown" and rows[13]["mouth"] == "talk"
    assert [(i.rule_id, i.source_frame_start) for i in issues] == [("DELETED_FRAME", 12)]


def test_T16_unknown_job_mapping_fails_closed(tmp_path):
    man = write_manifest(tmp_path / "man", {"c1": 40})
    write_video(tmp_path / "exp", "c1", states(40), name="job99", job=(99, 0, 39), segments=[(99, 0, 39)])
    res, issues = run(tmp_path, tmp_path / "exp", man)
    assert res.blocked and rules(issues, "BAD_FRAME_MAP", "blocker")


def test_T16_data_start_offset_fails_closed(tmp_path):
    man = write_manifest(tmp_path / "man", {"c1": 40})
    write_video(tmp_path / "exp", "c1", states(40), data_start=5)
    res, issues = run(tmp_path, tmp_path / "exp", man)
    assert res.blocked and any("start_frame=5" in i.observed for i in rules(issues, "BAD_FRAME_MAP"))


def test_T17_vfr_or_step_rejected(tmp_path):
    from dms_lab.preflight import run_preflight
    cfg = load_config(overrides={"media": {"fps_num": 25, "frame_step": 2}})
    r = {x["check"]: x["status"] for x in run_preflight(cfg, cvat="off", manifest_dir=tmp_path)}
    assert r["media CFR 30/1, frame_step 1"] == "FAIL"
    man = write_manifest(tmp_path / "man", {"c1": 40}, fps=(25, 1))
    write_video(tmp_path / "exp", "c1", states(40))
    res, issues = run(tmp_path, tmp_path / "exp", man)
    assert res.blocked and "CFR" in rules(issues, "BAD_FRAME_MAP")[0].expected
    write_video(tmp_path / "exp2", "c1", states(40), frame_filter="step=2")
    man2 = write_manifest(tmp_path / "man2", {"c1": 40})
    res2, issues2 = run(tmp_path / "b", tmp_path / "exp2", man2)
    assert res2.blocked


def test_T24_zip_traversal_rejected(tmp_path):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../../etc/annotations.xml", "<annotations/>")
    with pytest.raises(ExportError, match="traversal"):
        load_exports(z)
    z2 = tmp_path / "abs.zip"
    with zipfile.ZipFile(z2, "w") as zf:
        zf.writestr("/abs/annotations.xml", "<annotations/>")
    with pytest.raises(ExportError):
        load_exports(z2)


def test_T24_zip_with_images_reads_only_xml(tmp_path):
    p = write_video(tmp_path / "x", "c1", states(30))
    z = tmp_path / "ok.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(p, "annotations.xml")
        zf.writestr("images/frame_000000.PNG", b"\x89PNG fake")
    pes = load_exports(z)
    assert len(pes) == 1 and pes[0].kind == "video"
    assert not (tmp_path / "images").exists()


def test_T24_malformed_xml_and_entities_rejected(tmp_path):
    (tmp_path / "bad.xml").write_text("<annotations><version>1.1</version><track", encoding="utf-8")
    with pytest.raises(ExportError, match="malformed"):
        load_exports(tmp_path / "bad.xml")
    (tmp_path / "xxe.xml").write_text('<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><annotations>&x;</annotations>')
    with pytest.raises(ExportError):
        load_exports(tmp_path / "xxe.xml")


def test_T24_invalid_manifest_and_missing_consent(tmp_path):
    d = tmp_path / "m"
    d.mkdir()
    (d / "clips.csv").write_text("clip_id,width\nc1,640\n")
    (d / "frame_map.csv").write_text("clip_id\n")
    with pytest.raises(ManifestError):
        load_manifest(d)
    man = write_manifest(tmp_path / "man", {"c1": 30}, permission="")
    write_video(tmp_path / "exp", "c1", states(30))
    res, issues = run(tmp_path, tmp_path / "exp", man)
    assert res.blocked and rules(issues, "NO_PERMISSION", "blocker")


def test_T24_cli_exit_codes(tmp_path):
    from dms_lab.__main__ import main
    (tmp_path / "bad.xml").write_text("<annotations>")
    man = write_manifest(tmp_path / "man", {"c1": 30})
    assert main(["normalize", "--input", str(tmp_path / "bad.xml"), "--out", str(tmp_path / "w"), "--manifest", str(man)]) == 1
    write_video(tmp_path / "exp", "c1", apply(states(30), 5, 9, eye_left="closed", eye_right="closed", eye="closed", eyes_closed_event="true"))
    assert main(["normalize", "--input", str(tmp_path / "exp"), "--out", str(tmp_path / "w2"), "--manifest", str(man)]) == 0
    assert main(["check", "--input", str(tmp_path / "w2"), "--out", str(tmp_path / "r")]) == 0     # errors but no blocker
    assert (tmp_path / "r" / "issues.csv").exists() and (tmp_path / "r" / "report.html").exists()
    man2 = write_manifest(tmp_path / "man2", {"c1": 30}, permission="")
    assert main(["normalize", "--input", str(tmp_path / "exp"), "--out", str(tmp_path / "w3"), "--manifest", str(man2)]) == 2
    assert main(["check", "--input", str(tmp_path / "w3"), "--out", str(tmp_path / "r3")]) == 2
    assert (tmp_path / "r3" / "summary.json").exists()



def test_eye_aggregate_table():
    T = {("open", "open"): "open", ("closed", "closed"): "closed", ("half", "open"): "half", ("half", "half"): "half",
         ("closed", "open"): "unknown", ("closed", "half"): "unknown", ("occluded", "closed"): "occluded", ("unknown", "open"): "unknown",
         ("occluded", "unknown"): "occluded"}
    for (l, r), v in T.items():
        assert aggregate_eye(l, r)[0] == v and aggregate_eye(r, l)[0] == v
    assert aggregate_eye("closed", "open")[1] == "asymmetric"


def test_state_rules_eye_mismatch_unknown_reason_gaze_down_not_phone(tmp_path):
    s = states(90)
    apply(s, 5, 9, eye_left="closed", eye_right="open", eye="closed")                    # mismatch (should be unknown+asymmetric)
    apply(s, 20, 29, gaze="unknown")                                                      # unknown without reason
    apply(s, 40, 79, head="down", gaze="cluster", phone_event="true")                    # head down, gaze not phone, but event true
    man = write_manifest(tmp_path / "man", {"c1": 90})
    write_video(tmp_path / "exp", "c1", s)
    _, issues = run(tmp_path, tmp_path / "exp", man)
    got = {(i.rule_id, i.field, i.source_frame_start) for i in issues}
    assert ("EYE_AGGREGATE_MISMATCH", "eye", 5) in got
    assert ("UNKNOWN_NO_REASON", "gaze", 20) in got
    assert ("EVENT_STATE_CONFLICT", "phone_event", 40) in got


def test_missed_event_and_unknown_with_observable_evidence(tmp_path):
    s = apply(states(90), 10, 49, gaze="phone")                         # 40 frames phone, event false -> missed
    apply(s, 60, 70, phone_event="unknown", review_reason="ambiguous_target", can_review="true")
    man = write_manifest(tmp_path / "man", {"c1": 90})
    write_video(tmp_path / "exp", "c1", s)
    _, issues = run(tmp_path, tmp_path / "exp", man)
    assert ("EVENT_STATE_CONFLICT", 10, 49) in {(i.rule_id, i.source_frame_start, i.source_frame_end) for i in issues}
    assert ("EVENT_UNKNOWN", 60) in {(i.rule_id, i.source_frame_start) for i in issues}


def test_report_html_escapes(tmp_path):
    from dms_lab.report import Issue, write_html
    i = Issue("SCHEMA_ENUM", "error", clip_id="<script>alert(1)</script>", observed="\"><img src=x onerror=alert(1)>",
              review_url="javascript:alert(1)")
    write_html(tmp_path / "r.html", [i], {"by_severity": {}, "by_rule": {}, "units_checked": {}}, "t")
    h = (tmp_path / "r.html").read_text()
    assert "<script>alert" not in h and "<img src" not in h and 'href="javascript' not in h


def test_issue_ids_stable():
    from dms_lab.report import Issue
    a = Issue("EVENT_DURATION", "error", clip_id="c", source_frame_start=1, source_frame_end=2, field="yawn")
    b = Issue("EVENT_DURATION", "error", clip_id="c", source_frame_start=1, source_frame_end=2, field="yawn", observed="other text")
    assert a.issue_id == b.issue_id and a.issue_id.startswith("EVENT_DURATION-")
