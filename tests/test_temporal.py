"""T09–T15: event thresholds, partial, overlap, unknown, keyframe inheritance."""
from fractions import Fraction

from helpers import BASE_STATE, apply, read_csv, rules, run, states, track_payload, write_manifest, write_video

from dms_lab.events import tiou
from dms_lab.timeutil import duration, meets_threshold, min_frames


def closed(seq, a, b, event=True):
    return apply(seq, a, b, eye_left="closed", eye_right="closed", eye="closed", eyes_closed_event="true" if event else "false")


def _run(tmp_path, seq, n=None):
    man = write_manifest(tmp_path / "man", {"c1": len(seq)})
    write_video(tmp_path / "exp", "c1", seq)
    return run(tmp_path, tmp_path / "exp", man)


def test_T09_closed_14_15_16_frames():
    assert [meets_threshold("gt_half_s", n, 30, 1) for n in (14, 15, 16)] == [False, False, True]
    assert min_frames("gt_half_s", 30, 1) == 16


def test_T09_pipeline_15_is_duration_error_16_ok(tmp_path):
    s = closed(states(120), 10, 24)          # 15 frames marked true
    s = closed(s, 60, 75)                    # 16 frames
    res, issues = _run(tmp_path, s)
    ev = {(e["start"], e["status"]) for e in res.events}
    assert ev == {("10", "review"), ("60", "confirmed")} or ev == {(10, "review"), (60, "confirmed")}
    d = rules(issues, "EVENT_DURATION")
    assert len(d) == 1 and d[0].source_frame_start == 10 and d[0].severity == "error"


def test_T10_yawn_phone_29_vs_30():
    assert [meets_threshold("ge_1s", n, 30, 1) for n in (29, 30)] == [False, True]


def test_T10_pipeline(tmp_path):
    s = apply(states(150), 10, 38, mouth="yawn", yawn_event="true")      # 29
    s = apply(s, 60, 89, mouth="yawn", yawn_event="true")                # 30
    s = apply(s, 100, 128, gaze="phone", phone_event="true")             # 29
    res, issues = _run(tmp_path, s)
    st = {(e["event"], int(e["start"])): e["status"] for e in res.events}
    assert st == {("yawn", 10): "review", ("yawn", 60): "confirmed", ("phone", 100): "review"}


def test_T11_150_240_count_91_true_at_150_false_at_241(tmp_path):
    assert duration(150, 240, 30, 1) == Fraction(91, 30)
    s = closed(states(300), 150, 240)
    res, issues = _run(tmp_path, s)
    e = [x for x in res.events if x["event"] == "eyes_closed"][0]
    assert (int(e["start"]), int(e["end"]), int(e["n_frames"]), e["status"]) == (150, 240, 91, "confirmed")
    assert e["duration_s"].startswith("3.0333")
    rows = read_csv(tmp_path / "work" / "states.csv")
    assert rows[150]["eyes_closed_event"] == "true" and rows[241]["eyes_closed_event"] == "false"
    assert issues == []


def test_T12_overlap_only_same_type_is_error(tmp_path):
    s = closed(states(120), 10, 40)
    s = apply(s, 20, 60, mouth="yawn", yawn_event="true")    # different type overlaps: allowed
    _, issues = _run(tmp_path, s)
    assert not rules(issues, "EVENT_OVERLAP")
    # same type from two driver tracks of the same driver -> overlap
    from dms_lab.base_checks import check_events, Ctx
    from helpers import CFG
    import csv
    work = tmp_path / "work"
    rows = read_csv(work / "events.csv")
    dup = dict(rows[0]); dup["start"], dup["end"] = "30", "45"
    with open(work / "events.csv", "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writerow(dup)
    ov = [i for i in check_events(Ctx(work, CFG)) if i.rule_id == "EVENT_OVERLAP"]
    assert len(ov) == 1 and ov[0].field == rows[0]["event"]


def test_T13_unknown_gap_is_not_bridged(tmp_path):
    s = closed(states(100), 10, 27)                                   # 18
    s = apply(s, 28, 32, eye_left="unknown", eye_right="unknown", eye="unknown", eyes_closed_event="unknown", review_reason="blur", can_review="true")
    s = closed(s, 33, 52)                                             # 20
    res, issues = _run(tmp_path, s)
    ev = [(int(e["start"]), int(e["end"]), e["status"]) for e in res.events]
    assert ev == [(10, 27, "confirmed"), (33, 52, "confirmed")]
    unk = read_csv(tmp_path / "work" / "unknown.csv")
    assert any(u["field"] == "eyes_closed_event" and u["start"] == "28" and u["end"] == "32" and u["reason"] == "blur" for u in unk)
    assert issues == []


def test_T14_clip_ends_mid_event_partial_end_pending(tmp_path):
    s = closed(states(60), 50, 59)        # 10 frames, touches end
    res, issues = _run(tmp_path, s)
    e = res.events[0]
    assert (e["partial_end"], e["status"]) == (1, "pending") or (e["partial_end"], e["status"]) == ("1", "pending")
    d = rules(issues, "EVENT_DURATION")
    assert len(d) == 1 and d[0].severity == "review"
    s2 = closed(states(60), 30, 59)       # long enough: confirmed with partial_end
    res2, _ = _run(tmp_path / "b", s2)
    assert res2.events[0]["status"] == "confirmed" and res2.events[0]["partial_end"] == 1


def test_T15_keyframes_outside_reappear(tmp_path):
    from dms_lab.cvat_xml import video_xml
    from helpers import BOX, CFG
    from dms_lab.normalize import run_normalize
    s10 = dict(BASE_STATE); s20 = {**BASE_STATE, "mouth": "talk"}
    s31 = {**BASE_STATE, "head": "left"}
    attrs = lambda st: [{"spec_id": f"face_state/{k}", "value": v} for k, v in st.items()]
    tr = {"label_id": "face_state", "frame": 10, "attributes": [{"spec_id": "face_state/role", "value": "driver"}, {"spec_id": "face_state/driver_id", "value": "d"}],
          "shapes": [{"frame": 10, "points": BOX, "outside": False, "attributes": attrs(s10)},
                     {"frame": 20, "points": BOX, "outside": False, "attributes": attrs(s20)},
                     {"frame": 25, "points": BOX, "outside": True, "attributes": attrs(s20)},
                     {"frame": 31, "points": BOX, "outside": False, "attributes": attrs(s31)}]}
    man = write_manifest(tmp_path / "man", {"c1": 40})
    (tmp_path / "exp").mkdir()
    (tmp_path / "exp" / "x.xml").write_text(video_xml({"tracks": [tr]}, task_id=7, name="day21-g00-state-c1", size=40, dense=False))
    res = run_normalize(tmp_path / "exp", tmp_path / "work", CFG, manifest_dir=man)
    rows = read_csv(tmp_path / "work" / "states.csv")
    assert rows[5]["obs"] == "no_track" and rows[5]["mouth"] == "unknown"
    assert rows[15]["mouth"] == "closed" and rows[15]["explicit"] == "0"
    assert rows[22]["mouth"] == "talk"
    assert all(rows[f]["visible_track"] == "0" and rows[f]["mouth"] == "unknown" for f in range(25, 31))
    assert rows[31]["head"] == "left" and rows[31]["explicit"] == "1" and rows[31]["mouth"] == "closed"
    assert rows[39]["head"] == "left"


def test_tiou_and_threshold_exact_fraction():
    assert tiou((150, 240), (152, 241)) == Fraction(89, 92)
