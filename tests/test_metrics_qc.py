"""T20, T21 (event matching), T26 (QC decision), landmark/state agreement basics."""
from fractions import Fraction

from dms_lab.metrics import landmark_agreement, match_events, state_agreement
from dms_lab.qc import Layer, QCInput, decide


def ev(s, e, clip="c1", name="eyes_closed", status="confirmed", ps=0, pe=0):
    return {"clip_id": clip, "event": name, "start": s, "end": e, "status": status, "partial_start": ps, "partial_end": pe}


def test_T20_tiou_and_boundary_errors():
    m = match_events([ev(150, 240)], [ev(152, 241)])
    p = m["pairs"][0]
    assert p["tiou_frac"] == "89/92" and (p["start_err"], p["end_err"]) == (2, 1) and p["boundary_ok"]
    assert (m["tp"], m["fp"], m["fn"], m["event_error_rate"]) == (1, 0, 0, 0.0)


def test_T21_one_to_one_leaves_fn():
    m = match_events([ev(100, 160), ev(170, 230)], [ev(100, 230)], tiou_thr=0.3)
    assert (m["tp"], m["fp"], m["fn"]) == (1, 0, 1)


def test_type_mismatch_counts_fp_and_fn_and_partial_excluded():
    m = match_events([ev(10, 50, name="yawn")], [ev(10, 50, name="phone")])
    assert (m["tp"], m["fp"], m["fn"]) == (0, 1, 1)
    m2 = match_events([ev(10, 59, pe=1)], [ev(14, 55)])
    assert m2["pairs"][0]["end_err"] is None and m2["pairs"][0]["start_err"] == 4 and not m2["pairs"][0]["boundary_ok"]
    m3 = match_events([ev(10, 20, status="pending")], [])
    assert m3["excluded"]["ref_pending"] == 1 and m3["n_units"] == "n/a"


def test_hungarian_prefers_more_pairs_then_iou():
    ref = [ev(0, 99), ev(100, 199)]
    pred = [ev(0, 120), ev(110, 199)]
    m = match_events(ref, pred, tiou_thr=0.5)
    assert m["tp"] == 2


def test_T26_decisions():
    L = lambda n, e, **k: Layer("x", n, e, **k)
    assert decide(QCInput([L(100, 5)]))["decision"] == "Release"            # exactly 5%
    assert decide(QCInput([L(100, 6)]))["decision"] == "Rework (partial)"
    assert decide(QCInput([L(100, 10)]))["decision"] == "Rework (partial)"  # exactly 10%
    assert decide(QCInput([L(100, 11)]))["decision"] == "Rework (batch)"
    assert decide(QCInput([L(100, 2, systemic=True)]))["decision"] == "Rework (batch)"
    assert decide(QCInput([L(100, 0)], reference_ok=False))["decision"] == "Hold"
    assert decide(QCInput([L(100, 0)], permission_ok=False))["decision"] == "Hold"
    assert decide(QCInput([L(100, 0, critical_unresolved=1)]))["decision"] == "Hold"
    # denominators per layer are never summed: 0/1000 landmarks + 1/4 events -> rework batch
    assert decide(QCInput([Layer("lm", 1000, 0), Layer("ev", 4, 1)]))["decision"] == "Rework (batch)"


def _lm(pid, x, y, vis="visible", frame="10"):
    return {"clip_id": "c1", "source_frame": frame, "role": "driver", "point_id": str(pid), "x": "" if x is None else str(x),
            "y": "" if y is None else str(y), "visibility": vis}


def test_landmark_agreement_counts_missing_status_and_tolerance():
    ref = [_lm(0, 100, 100), _lm(1, 110, 100, "occluded"), _lm(2, None, None, "outside"), _lm(3, 120, 100)]
    pred = [_lm(0, 104, 103), _lm(1, 128, 100, "occluded"), _lm(2, None, None, "outside")]
    faces = [{"clip_id": "c1", "source_frame": "10", "role": "driver", "x1": 0, "y1": 0, "x2": 300, "y2": 400}]
    r = landmark_agreement(ref, pred, faces, point_ids=[0, 1, 2, 3])
    assert (r["points_expected"], r["missing"], r["status_errors"], r["evaluable_coords"], r["within_tolerance"]) == (4, 1, 0, 2, 2)
    assert r["point_errors"] == 1 and r["nme"] is not None


def test_state_agreement_unknown_excluded_and_reported():
    mk = lambda f, eye: {"clip_id": "c1", "task_frame": str(f), "visible_track": "1", "eye": eye}
    ref = [mk(0, "open"), mk(1, "closed"), mk(2, "unknown")]
    pred = [mk(0, "open"), mk(1, "open"), mk(2, "unknown")]
    r = state_agreement(ref, pred, ["eye"])
    assert r["fields"]["eye"]["n"] == 2 and r["fields"]["eye"]["excluded_ref_unknown"] == 1 and r["fields"]["eye"]["agreement"] == 0.5


def test_qc_form_template_stills_get_landmark_items_only(tmp_path):
    import csv as _csv
    from dms_lab.qc import QC_ITEMS, write_qc_form_template
    out = tmp_path / "qc_form.csv"
    write_qc_form_template(out, ["g01-c1", "g01-c1r"], "v1", stills=frozenset({"g01-c1r"}))
    rows = list(_csv.DictReader(out.open(encoding="utf-8")))
    video = [r["item_id"] for r in rows if r["clip_id"] == "g01-c1"]
    still = [r["item_id"] for r in rows if r["clip_id"] == "g01-c1r"]
    assert video == list(QC_ITEMS)
    assert still == ["A6", "A7", "A8"]
    assert all(r["version"] == "v1" and r["result"] == "" for r in rows)


def test_every_rule_has_help_and_report_explains_flags(tmp_path):
    from dms_lab.base_checks import RULES
    from dms_lab.report import Issue, write_html
    from dms_lab.rule_help import RULE_HELP
    assert set(RULES) <= set(RULE_HELP)
    out = tmp_path / "report.html"
    write_html(out, [Issue("EVENT_DURATION", "error", clip_id="g01-c1", source_frame_start=1, source_frame_end=9)],
               {"flags_total": 1, "by_severity": {"error": 1}}, "t")
    doc = out.read_text(encoding="utf-8")
    assert "Cách đọc báo cáo này" in doc and 'id="rule-EVENT_DURATION"' in doc and 'href="#rule-EVENT_DURATION"' in doc
    assert "rule-SCHEMA_ENUM" not in doc          # only rules present in this report
