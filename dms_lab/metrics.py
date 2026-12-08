"""Comparison metrics between a *reference* and a *prediction* (normalized CSV rows).

Use for: annotator-vs-annotator agreement (overlap subset), before/after against an adjudicated
reference. Two annotators are NOT gold; adjudicate first. If no reference exists, report
``not_evaluated`` — never fabricate accuracy.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from fractions import Fraction

from .events import tiou


# --------------------------------------------------------------------------- assignment
def _hungarian_max(weights: list[list[int]]) -> list[tuple[int, int]]:
    """Maximum-weight assignment (rectangular, non-negative ints). Returns matched (row, col) with weight>0."""
    n_r, n_c = len(weights), len(weights[0]) if weights else 0
    if n_r == 0 or n_c == 0:
        return []
    n = max(n_r, n_c)
    big = max(max(r) for r in weights) if weights else 0
    cost = [[big - (weights[i][j] if i < n_r and j < n_c else 0) for j in range(n)] for i in range(n)]
    INF = float("inf")
    u, v, p, way = [0] * (n + 1), [0] * (n + 1), [0] * (n + 1), [0] * (n + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [INF] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], INF, 0
            for j in range(1, n + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    out = []
    for j in range(1, n + 1):
        i = p[j]
        if i and i - 1 < n_r and j - 1 < n_c and weights[i - 1][j - 1] > 0:
            out.append((i - 1, j - 1))
    return sorted(out)


# --------------------------------------------------------------------------- events
def match_events(ref: list[dict], pred: list[dict], *, tiou_thr: float = 0.5, tol_frames: int = 3) -> dict:
    """One-to-one matching per (clip_id, driver-agnostic, event). Max #pairs, then max total tIoU.

    Rows need: clip_id, event, start, end, status, partial_start, partial_end.
    Pending rows (both sides) are excluded and counted separately.
    """
    def key(r):
        return (r["clip_id"], r["event"])

    excluded = {"ref_pending": sum(1 for r in ref if r.get("status") == "pending"),
                "pred_pending": sum(1 for r in pred if r.get("status") == "pending")}
    R = [r for r in ref if r.get("status") != "pending"]
    P = [r for r in pred if r.get("status") != "pending"]
    groups = defaultdict(lambda: ([], []))
    for r in R:
        groups[key(r)][0].append(r)
    for r in P:
        groups[key(r)][1].append(r)
    pairs, fps, fns = [], [], []
    SCALE = 10 ** 6
    for k in sorted(groups):
        rs, ps = groups[k]
        rs = sorted(rs, key=lambda r: (int(r["start"]), int(r["end"])))
        ps = sorted(ps, key=lambda r: (int(r["start"]), int(r["end"])))
        w = []
        for r in rs:
            row = []
            for p in ps:
                t = tiou((int(r["start"]), int(r["end"])), (int(p["start"]), int(p["end"])))
                row.append(SCALE * 1000 + int(t * SCALE) if t >= Fraction(tiou_thr).limit_denominator(1000) and t > 0 else 0)
            w.append(row)
        m = _hungarian_max(w) if rs and ps else []
        mr, mp = {i for i, _ in m}, {j for _, j in m}
        for i, j in m:
            r, p = rs[i], ps[j]
            t = tiou((int(r["start"]), int(r["end"])), (int(p["start"]), int(p["end"])))
            se = None if str(r.get("partial_start", "0")) == "1" else abs(int(p["start"]) - int(r["start"]))
            ee = None if str(r.get("partial_end", "0")) == "1" else abs(int(p["end"]) - int(r["end"]))
            ok = all(e is None or e <= tol_frames for e in (se, ee))
            pairs.append({"clip_id": k[0], "event": k[1], "ref": (int(r["start"]), int(r["end"])), "pred": (int(p["start"]), int(p["end"])),
                          "tiou": float(t), "tiou_frac": f"{t.numerator}/{t.denominator}", "start_err": se, "end_err": ee, "boundary_ok": ok})
        fns += [{"clip_id": k[0], "event": k[1], "ref": (int(rs[i]["start"]), int(rs[i]["end"]))} for i in range(len(rs)) if i not in mr]
        fps += [{"clip_id": k[0], "event": k[1], "pred": (int(ps[j]["start"]), int(ps[j]["end"]))} for j in range(len(ps)) if j not in mp]
    tp, fp, fn = len(pairs), len(fps), len(fns)
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    f1 = 2 * prec * rec / (prec + rec) if prec and rec else (0.0 if (prec == 0 or rec == 0) else None)
    bad = sum(1 for p in pairs if not p["boundary_ok"])
    denom = tp + fp + fn
    return {"tp": tp, "fp": fp, "fn": fn, "precision": prec, "recall": rec, "f1": f1,
            "boundary_violations": bad, "event_error_rate": (bad + fp + fn) / denom if denom else None,
            "n_units": denom if denom else "n/a", "pairs": pairs, "false_positives": fps, "false_negatives": fns,
            "excluded": excluded, "tiou_threshold": tiou_thr, "tolerance_frames": tol_frames,
            "excluded_endpoints": sum((p["start_err"] is None) + (p["end_err"] is None) for p in pairs)}


# --------------------------------------------------------------------------- states
def state_agreement(ref: list[dict], pred: list[dict], fields: list[str]) -> dict:
    """Per-field confusion/macro-F1/kappa on frames where both tracks are visible; unknown reported separately."""
    pk = {(r["clip_id"], r["task_frame"]): r for r in pred}
    out = {}
    any_err = 0
    n_frames = 0
    for r in ref:
        p = pk.get((r["clip_id"], r["task_frame"]))
        if p is None or r["visible_track"] != "1":
            continue
        n_frames += 1
        if p["visible_track"] != "1" or any(r[f] != p.get(f) for f in fields):
            any_err += 1
    for f in fields:
        conf = Counter()
        unk_ref = unk_both = 0
        for r in ref:
            p = pk.get((r["clip_id"], r["task_frame"]))
            if p is None or r["visible_track"] != "1":
                continue
            pv = p.get(f) if p["visible_track"] == "1" else "unknown"
            if r[f] == "unknown":
                unk_ref += 1
                unk_both += pv == "unknown"
                continue
            conf[(r[f], pv)] += 1
        n = sum(conf.values())
        classes = sorted({a for a, _ in conf})
        f1s, recs = {}, {}
        for c in classes:
            tp = conf[(c, c)]
            fp = sum(v for (a, b), v in conf.items() if b == c and a != c)
            fn = sum(v for (a, b), v in conf.items() if a == c and b != c)
            pr = tp / (tp + fp) if tp + fp else 0.0
            rc = tp / (tp + fn) if tp + fn else 0.0
            f1s[c] = 2 * pr * rc / (pr + rc) if pr + rc else 0.0
            recs[c] = rc
        agree = sum(v for (a, b), v in conf.items() if a == b)
        po = agree / n if n else None
        pe = None
        kappa = None
        if n:
            ra = Counter()
            pa = Counter()
            for (a, b), v in conf.items():
                ra[a] += v
                pa[b] += v
            pe = sum(ra[c] * pa[c] for c in set(ra) | set(pa)) / (n * n)
            kappa = (po - pe) / (1 - pe) if pe is not None and pe < 1 else None
        out[f] = {"n": n, "excluded_ref_unknown": unk_ref, "unknown_agreement": unk_both, "agreement": po,
                  "macro_f1": sum(f1s.values()) / len(f1s) if f1s else None, "per_class_f1": f1s, "per_class_recall": recs,
                  "cohen_kappa": kappa, "confusion": {f"{a}->{b}": v for (a, b), v in sorted(conf.items())}}
    return {"fields": out, "frames": n_frames, "frames_any_error": any_err,
            "frame_error_rate": any_err / n_frames if n_frames else None}


# --------------------------------------------------------------------------- landmarks
def _face_key(rows):
    return {(r["clip_id"], r["source_frame"], r["role"]): r for r in rows}


def landmark_agreement(ref_lm: list[dict], pred_lm: list[dict], ref_faces: list[dict], *, tol_vis: float = 5, tol_occ: float = 20,
                       point_ids: list[int] | None = None) -> dict:
    """Match faces by (clip_id, source_frame, role); compare every expected point ID (missing counts as error)."""
    point_ids = point_ids if point_ids is not None else list(range(50))
    def index(rows):
        d = defaultdict(dict)
        for r in rows:
            if str(r["point_id"]).isdigit():
                d[(r["clip_id"], r["source_frame"], r["role"])].setdefault(int(r["point_id"]), r)
        return d
    R, P = index(ref_lm), index(pred_lm)
    diag = {}
    for f in ref_faces:
        diag[(f["clip_id"], f["source_frame"], f["role"])] = math.hypot(float(f["x2"]) - float(f["x1"]), float(f["y2"]) - float(f["y1"]))
    expected = missing = status_err = evaluable = within = errors = 0
    errs_norm = []
    status_conf = Counter()
    per_face = {}
    for fk, rp in sorted(R.items()):
        pp = P.get(fk, {})
        fe = 0
        for pid in point_ids:
            r = rp.get(pid)
            if r is None:
                continue
            expected += 1
            p = pp.get(pid)
            if p is None:
                missing += 1
                fe += 1
                status_conf[(r["visibility"], "missing")] += 1
                continue
            status_conf[(r["visibility"], p["visibility"])] += 1
            bad = r["visibility"] != p["visibility"]
            status_err += bad
            if not (r["visibility"] == "outside" or p["visibility"] == "outside" or p["x"] == "" or r["x"] == ""):
                evaluable += 1
                dx, dy = abs(float(p["x"]) - float(r["x"])), abs(float(p["y"]) - float(r["y"]))
                tol = tol_vis if r["visibility"] == "visible" else tol_occ
                if dx <= tol and dy <= tol:
                    within += 1
                else:
                    bad = True
                d = diag.get(fk)
                if d and d > 0:
                    errs_norm.append(math.hypot(dx, dy) / d)
            fe += bad
        errors += fe
        per_face[f"{fk[0]}@{fk[1]}"] = fe
    return {"faces_ref": len(R), "faces_pred_matched": sum(1 for k in R if k in P), "points_expected": expected,
            "missing": missing, "status_errors": status_err, "evaluable_coords": evaluable, "within_tolerance": within,
            "coord_errors": evaluable - within, "point_errors": errors, "point_error_rate": errors / expected if expected else None,
            "nme": sum(errs_norm) / len(errs_norm) if errs_norm else None, "nme_n": len(errs_norm),
            "status_confusion": {f"{a}->{b}": v for (a, b), v in sorted(status_conf.items())},
            "tolerance_px": {"visible": tol_vis, "occluded": tol_occ}, "errors_per_face": per_face}
