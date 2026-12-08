"""Build CVAT raw-annotation payloads (``PUT /api/{tasks,jobs}/{id}/annotations``) from frame truths.

Used for demo snapshots (blank / prepared / review_ready / corrected) and, in the coach repo,
for gold tasks and simulated submissions. Label/attribute IDs are always looked up by *name*
from the live server; nothing is hard-coded.
"""
from __future__ import annotations

from typing import Iterable, Sequence

from .config import LabConfig
from .events import expected_event_attr
from .schema import event_defs


class LabelIndex:
    def __init__(self, labels: list[dict]):
        self.by_name = {l["name"]: l for l in labels if not l.get("has_parent")}

    def label_id(self, name: str) -> int:
        return self.by_name[name]["id"]

    def attr_id(self, label: str, attr: str) -> int:
        for a in self.by_name[label]["attributes"]:
            if a["name"] == attr:
                return a["id"]
        raise KeyError(f"{label}.{attr}")

    def attr_names(self, label: str) -> dict[int, str]:
        return {a["id"]: a["name"] for a in self.by_name[label]["attributes"]}

    def sub_id(self, skeleton: str, sub: str) -> int:
        for s in self.by_name[skeleton]["sublabels"]:
            if s["name"] == sub:
                return s["id"]
        raise KeyError(f"{skeleton}.{sub}")

    def sub_names(self, skeleton: str) -> dict[int, str]:
        return {s["id"]: s["name"] for s in self.by_name[skeleton]["sublabels"]}


def frame_attr_values(truths: Sequence, cfg: LabConfig) -> list[dict | None]:
    """Per frame: full mutable attribute dict an expert annotator would set (None when outside)."""
    states = [t.states if t.visible else None for t in truths]
    fps_num, fps_den = cfg.fps_num, cfg.fps_den
    ev_vals = {}
    for name, d in event_defs(cfg).items():
        ev_vals[d["attribute"]] = expected_event_attr(states, d["evidence"]["field"], d["evidence"]["value"], d["rule"],
                                                      fps_num, fps_den)
    out: list[dict | None] = []
    last = len(truths) - 1
    for i, st in enumerate(states):
        if st is None:
            out.append(None)
            continue
        row = dict(st)
        for attr, vals in ev_vals.items():
            row[attr] = vals[i]
        out.append(row)
    # partial events at clip boundary need review_reason=partial_event when below threshold
    from .events import event_rows_from_attr
    for name, d in event_defs(cfg).items():
        vals = [r[d["attribute"]] if r else None for r in out]
        for ev in event_rows_from_attr(vals, clip_id="", driver_id="", event=name, rule=d["rule"], fps_num=fps_num, fps_den=fps_den):
            if ev.status == "pending":
                for i in range(ev.start, ev.end + 1):
                    if out[i]["review_reason"] == "none":
                        out[i]["review_reason"] = "partial_event"
                        out[i]["can_review"] = "true"
    return out


def build_state_track(truths: Sequence, cfg: LabConfig, labels: LabelIndex, *, driver_id: str,
                      attr_override: dict[int, dict] | None = None, box_every: int = 0) -> dict:
    """One rectangle track for the driver face with mutable attrs; keyframe on every change."""
    lab = cfg.taxonomy["state_label"]
    vals = frame_attr_values(truths, cfg)
    if attr_override:
        for f, ov in attr_override.items():
            if vals[f] is not None:
                vals[f] = {**vals[f], **ov}
    mutable = [a for a in labels.by_name[lab]["attributes"] if a["mutable"]]
    shapes = []
    prev_vals = None
    prev_vis = None
    last_box = None
    for i, t in enumerate(truths):
        v = vals[i]
        vis = v is not None
        key = vis != prev_vis or (vis and v != prev_vals) or (vis and box_every and i % box_every == 0)
        if not key:
            continue
        if vis:
            box = list(t.box)
            last_box = box
            attrs = [{"spec_id": a["id"], "value": str(v.get(a["name"], a["default_value"]))} for a in mutable]
        else:
            box = last_box or [0.0, 0.0, 10.0, 10.0]
            # CVAT stores the previous mutable values on an outside keyframe; mirror that for exact round-trips
            attrs = [{"spec_id": a["id"], "value": str(prev_vals.get(a["name"], a["default_value"]))} for a in mutable] if prev_vals else []
        shapes.append({"type": "rectangle", "frame": i, "points": [round(x, 2) for x in box], "outside": not vis,
                       "occluded": False, "z_order": 0, "rotation": 0.0, "attributes": attrs})
        prev_vals, prev_vis = v, vis
    if not shapes or (shapes[0]["frame"] != 0 and not truths[0].visible):
        pass
    return {
        "label_id": labels.label_id(lab), "frame": shapes[0]["frame"], "group": 0, "source": "manual",
        "attributes": [{"spec_id": labels.attr_id(lab, "role"), "value": "driver"},
                       {"spec_id": labels.attr_id(lab, "driver_id"), "value": driver_id}],
        "shapes": shapes, "elements": [],
    }


def build_landmark_shapes(frame_index: int, truth, cfg: LabConfig, labels: LabelIndex, *, group: int, face_uid: str,
                          role: str = "driver", skip_skeletons: Iterable[str] = (), point_override: dict | None = None) -> list[dict]:
    """Face box + 7 skeleton shapes sharing one CVAT group for one face on one image frame."""
    point_override = point_override or {}
    out = [{
        "type": "rectangle", "frame": frame_index, "label_id": labels.label_id(cfg.taxonomy["face_label"]), "group": group,
        "points": [round(x, 2) for x in truth.box], "occluded": False, "outside": False, "z_order": 0, "rotation": 0.0,
        "source": "manual",
        "attributes": [{"spec_id": labels.attr_id("face", "role"), "value": role},
                       {"spec_id": labels.attr_id("face", "face_uid"), "value": face_uid}],
    }]
    for name, sk in cfg.skeletons.items():
        if name in skip_skeletons:
            continue
        elems = []
        reasons = set()
        for pid in sk.ids:
            x, y, vis, reason = point_override.get(pid, truth.landmarks[pid])
            if reason != "none":
                reasons.add(reason)
            elems.append({"type": "points", "frame": frame_index, "label_id": labels.sub_id(name, cfg.point_label(pid)),
                          "points": [round(x, 2), round(y, 2)], "outside": vis == "outside", "occluded": vis == "occluded",
                          "z_order": 0, "rotation": 0.0, "attributes": [], "source": "manual", "group": 0})
        reason = sorted(reasons)[0] if reasons else "none"
        out.append({"type": "skeleton", "frame": frame_index, "label_id": labels.label_id(name), "group": group,
                    "points": [], "occluded": False, "outside": False, "z_order": 0, "rotation": 0.0, "source": "manual",
                    "attributes": [{"spec_id": labels.attr_id(name, "visibility_reason"), "value": reason}],
                    "elements": elems})
    return out


# ----------------------------------------------------------------------------- symbolic payloads
class SymbolicIndex(LabelIndex):
    """LabelIndex over the *local* label JSON: ids are names ("label", "label/attr", "skeleton/sub").

    Payloads built with it are server-independent (snapshots, fixtures) and are resolved to real
    IDs with :func:`resolve_payload` right before a PUT.
    """

    def __init__(self, labels: list[dict]):
        sym = []
        for l in labels:
            l2 = {**l, "id": l["name"], "attributes": [{**a, "id": f"{l['name']}/{a['name']}"} for a in l.get("attributes", [])]}
            if l.get("sublabels"):
                l2["sublabels"] = [{**s, "id": f"{l['name']}/{s['name']}"} for s in l["sublabels"]]
            sym.append(l2)
        super().__init__(sym)


def resolve_payload(payload: dict, idx: LabelIndex) -> dict:
    """Symbolic (name-based) payload -> server payload with numeric IDs."""
    def lab(x):
        return idx.label_id(x) if isinstance(x, str) else x

    def attrs(label, lst):
        return [{"spec_id": idx.attr_id(label, a["spec_id"].split("/", 1)[1]) if isinstance(a["spec_id"], str) else a["spec_id"],
                 "value": a["value"]} for a in lst]

    def shape(s, label=None):
        out = dict(s)
        lname = s["label_id"] if isinstance(s.get("label_id"), str) else label
        if isinstance(s.get("label_id"), str):
            if "/" in s["label_id"]:
                sk, sub = s["label_id"].split("/", 1)
                out["label_id"] = idx.sub_id(sk, sub)
            else:
                out["label_id"] = lab(s["label_id"])
        if "attributes" in s and lname and "/" not in lname:
            out["attributes"] = attrs(lname, s["attributes"])
        if s.get("elements"):
            out["elements"] = [shape(e) for e in s["elements"]]
        return out

    tracks = []
    for t in payload.get("tracks", []):
        lname = t["label_id"]
        t2 = shape(t)
        t2["shapes"] = [{**sh, "attributes": attrs(lname, sh["attributes"])} for sh in t["shapes"]]
        tracks.append(t2)
    return {"version": 0, "tags": [], "shapes": [shape(s) for s in payload.get("shapes", [])], "tracks": tracks}


def symbolize_payload(raw: dict, idx: LabelIndex) -> dict:
    """Server annotations JSON -> symbolic payload (for backups and equivalence checks)."""
    lname = {l["id"]: l["name"] for l in idx.by_name.values()}
    aname = {a["id"]: f"{l['name']}/{a['name']}" for l in idx.by_name.values() for a in l["attributes"]}
    sname = {s["id"]: f"{l['name']}/{s['name']}" for l in idx.by_name.values() for s in l.get("sublabels", [])}

    def conv_attrs(lst):
        return sorted(({"spec_id": aname.get(a["spec_id"], a["spec_id"]), "value": a["value"]} for a in lst), key=lambda a: a["spec_id"])

    def shape(s):
        out = {k: s[k] for k in ("type", "frame", "group", "outside", "occluded") if k in s}
        out["label_id"] = lname.get(s["label_id"]) or sname.get(s["label_id"], s["label_id"])
        out["points"] = [round(float(p), 2) for p in s.get("points", [])]
        out["attributes"] = conv_attrs(s.get("attributes", []))
        if s.get("elements"):
            out["elements"] = sorted((shape(e) for e in s["elements"]), key=lambda e: e["label_id"])
        return out

    tracks = []
    for t in raw.get("tracks", []):
        tracks.append({"label_id": lname.get(t["label_id"], t["label_id"]), "frame": t["frame"], "group": t.get("group", 0),
                       "attributes": conv_attrs(t.get("attributes", [])),
                       "shapes": [{"type": sh["type"], "frame": sh["frame"], "outside": sh["outside"],
                                   "points": [round(float(p), 2) for p in sh["points"]], "attributes": conv_attrs(sh.get("attributes", []))}
                                  for sh in sorted(t["shapes"], key=lambda x: x["frame"])]})
    shapes = sorted((shape(s) for s in raw.get("shapes", [])), key=lambda s: (s["frame"], s.get("group", 0), s["label_id"]))
    return {"shapes": shapes, "tracks": tracks}


def canonical(payload: dict) -> dict:
    """Canonical symbolic form for equivalence (drops ids/source/z_order/rotation)."""
    return symbolize_payload(payload, _IdentityIndex())


class _IdentityIndex(LabelIndex):
    def __init__(self):
        self.by_name = {}
