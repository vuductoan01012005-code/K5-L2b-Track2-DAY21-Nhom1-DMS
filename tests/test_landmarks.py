"""T01–T05: landmark structure rules."""
import math

from helpers import face_truth, landmark_shapes, rules, run, write_images, write_manifest

NAME = "c1_f00010.png"


def _setup(tmp_path, shapes, names=(NAME,)):
    man = write_manifest(tmp_path / "man", {"c1": 30}, {"c1": [10]})
    exp = write_images(tmp_path / "exp", shapes, list(names))
    return run(tmp_path, exp.parent, man)


def test_T01_clean_50_ids_7_clusters_pass(tmp_path):
    res, issues = _setup(tmp_path, landmark_shapes(0))
    lm = res.landmarks
    assert len(lm) == 50 and sorted(int(r["point_id"]) for r in lm) == list(range(50))
    assert {r["skeleton"] for r in lm} == {"longmaytrai", "longmayphai", "songmui", "mattrai", "matphai", "moingoai", "moitrong"}
    assert issues == []


def test_T02_missing_duplicate_wrong_skeleton_are_separate_errors(tmp_path):
    shapes = landmark_shapes(0)
    sk = next(s for s in shapes if s["label_id"] == "mattrai")
    sk["elements"] = [e for e in sk["elements"] if e["label_id"] != "mattrai/p15"]            # missing 15
    dup = next(s for s in shapes if s["label_id"] == "songmui")
    shapes.append({**dup, "elements": [dict(e) for e in dup["elements"]]})                     # duplicate 10..13
    lip = next(s for s in shapes if s["label_id"] == "moitrong")
    lip["elements"][0] = {**lip["elements"][0], "label_id": "moitrong/p30"}                    # wrong skeleton (30 in inner lip)
    _, issues = _setup(tmp_path, shapes)
    assert [i.point_id for i in rules(issues, "MISSING_POINT_ID")] == [15, 42]
    assert sorted(i.point_id for i in rules(issues, "DUPLICATE_POINT_ID")) == [10, 11, 12, 13, 30]
    wrong = rules(issues, "SCHEMA_ENUM")
    assert len(wrong) == 1 and wrong[0].point_id == "30" and wrong[0].field == "skeleton"
    assert all(i.severity == "error" for i in rules(issues, "MISSING_POINT_ID") + rules(issues, "DUPLICATE_POINT_ID"))


def test_T03_two_faces_one_group_or_driver_missing(tmp_path):
    a = landmark_shapes(0, group=1, face_uid="f1", role="driver")
    b = landmark_shapes(0, face_truth(dx=150), group=1, face_uid="f2", role="passenger")
    _, issues = _setup(tmp_path, a + b)
    assert any(i.rule_id == "BAD_GROUP" and "2 face boxes" in i.observed for i in issues)
    assert len(rules(issues, "DUPLICATE_POINT_ID")) == 50
    # passenger only (no driver face) -> MISSING_DRIVER error, faces kept apart in their own groups
    c = landmark_shapes(0, group=2, face_uid="f2", role="passenger")
    _, issues2 = _setup(tmp_path / "b", c)
    assert [i.rule_id for i in issues2] == ["MISSING_DRIVER"]


def test_T04_nan_and_visible_out_of_frame_two_errors_outside_null_ok(tmp_path):
    t = face_truth()
    ov = {0: (float("nan"), float("nan"), "visible", "none"), 9: (700.0, 220.0, "visible", "none"),
          13: (t.landmarks[13][0], t.landmarks[13][1], "outside", "hand")}
    res, issues = _setup(tmp_path, landmark_shapes(0, t, override=ov))
    assert [i.rule_id for i in issues] == ["INVALID_COORD", "OUT_OF_FRAME_VISIBLE"]
    p13 = next(r for r in res.landmarks if r["point_id"] == 13)
    assert p13["x"] == "" and p13["y"] == "" and p13["visibility"] == "outside" and p13["visibility_reason"] == "hand"


def test_T05_mask_lips_all_outside_with_reason_pass(tmp_path):
    _, issues = _setup(tmp_path, landmark_shapes(0, face_truth(mask=True)))
    assert issues == []


def test_outside_without_reason_and_visibility_min_flag_review(tmp_path):
    t = face_truth()
    ov = {p: (*t.landmarks[p][:2], "outside", "none") for p in (30, 31, 32, 33, 34, 35, 36)}
    _, issues = _setup(tmp_path, landmark_shapes(0, t, override=ov))
    assert {i.rule_id for i in issues} == {"OUTSIDE_REASON", "VISIBILITY_MIN"}
    assert all(i.severity == "review" for i in issues)


def test_group_zero_is_bad_group(tmp_path):
    _, issues = _setup(tmp_path, landmark_shapes(0, group=0))
    assert "BAD_GROUP" in {i.rule_id for i in issues}


def test_unknown_image_fails_closed(tmp_path):
    res, issues = _setup(tmp_path, landmark_shapes(0), names=("not_in_manifest.png",))
    assert res.blocked and rules(issues, "BAD_FRAME_MAP", "blocker")
