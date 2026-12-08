"""Generate CVAT label definitions from the approved YAML schema (never hard-code server IDs)."""
from __future__ import annotations

import json
from pathlib import Path

from .config import LabConfig

# Layout of the 50 points for the CVAT skeleton SVG (face half-width = 1, x right, y down). Display only.
SVG_TEMPLATE: dict[int, tuple[float, float]] = {
    0: (-0.74, -0.43),
    1: (-0.605, -0.47242640687119286),
    2: (-0.47, -0.49),
    3: (-0.33499999999999996, -0.47242640687119286),
    4: (-0.2, -0.43),
    5: (0.2, -0.43),
    6: (0.335, -0.47242640687119286),
    7: (0.47000000000000003, -0.49),
    8: (0.605, -0.47242640687119286),
    9: (0.74, -0.43),
    10: (0.0, -0.2),
    11: (0.0, -0.033333333333333354),
    12: (0.0, 0.1333333333333333),
    13: (0.0, 0.3),
    14: (-0.63, -0.16),
    15: (-0.525, -0.23500000000000001),
    16: (-0.42, -0.26),
    17: (-0.315, -0.23500000000000001),
    18: (-0.21, -0.16),
    19: (-0.315, -0.09999999999999999),
    20: (-0.42, -0.07999999999999999),
    21: (-0.525, -0.09999999999999999),
    22: (0.21, -0.16),
    23: (0.315, -0.23500000000000001),
    24: (0.42, -0.26),
    25: (0.525, -0.23500000000000001),
    26: (0.63, -0.16),
    27: (0.525, -0.09999999999999999),
    28: (0.42, -0.07999999999999999),
    29: (0.315, -0.09999999999999999),
    30: (-0.30175, 0.66),
    31: (-0.20116666666666666, 0.5858),
    32: (-0.10058333333333333, 0.5593),
    33: (0.0, 0.554),
    34: (0.10058333333333333, 0.5593),
    35: (0.20116666666666666, 0.5858),
    36: (0.30175, 0.66),
    37: (0.20116666666666666, 0.8483),
    38: (0.10058333333333333, 0.9155500000000001),
    39: (0.0, 0.929),
    40: (-0.10058333333333333, 0.9155500000000001),
    41: (-0.20116666666666666, 0.8483),
    42: (-0.20519000000000004, 0.66),
    43: (-0.10259500000000002, 0.642),
    44: (0.0, 0.6375000000000001),
    45: (0.10259500000000002, 0.642),
    46: (0.20519000000000004, 0.66),
    47: (0.10259500000000002, 0.78852),
    48: (0.0, 0.82065),
    49: (-0.10259500000000002, 0.78852),
}

COLORS = {"face_state": "#33ddff", "face": "#ffcc33", "longmaytrai": "#ff6037", "longmayphai": "#ff6037",
          "songmui": "#b83df5", "mattrai": "#3df53d", "matphai": "#3df53d", "moingoai": "#fa3253", "moitrong": "#24b353"}


def _select(name: str, values: list[str], default: str, mutable: bool) -> dict:
    values = [str(v) for v in values]
    if default not in values:
        raise ValueError(f"default {default} not in {values} for {name}")
    # CVAT shows the first value as default for select; keep default first.
    ordered = [default] + [v for v in values if v != default]
    return {"name": name, "mutable": mutable, "input_type": "select", "default_value": default, "values": ordered}


def state_labels(cfg: LabConfig) -> list[dict]:
    tax = cfg.taxonomy
    d = tax["defaults"]
    attrs = [
        _select("role", tax["immutable_fields"]["role"], "driver", False),
        {"name": "driver_id", "mutable": False, "input_type": "text", "default_value": "", "values": [""]},
    ]
    for f, vals in tax["state_fields"].items():
        attrs.append(_select(f, vals, d[f], True))
    attrs.append({"name": "can_review", "mutable": True, "input_type": "checkbox", "default_value": "false", "values": ["false"]})
    for f, vals in tax["event_fields"].items():
        attrs.append(_select(f, vals, d[f], True))
    return [{"name": tax["state_label"], "type": "rectangle", "color": COLORS["face_state"], "attributes": attrs}]


def _svg(cfg: LabConfig, name: str) -> str:
    sk = cfg.skeletons[name]
    can = SVG_TEMPLATE
    xs = [p[0] for p in can.values()]
    ys = [p[1] for p in can.values()]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)

    def tr(pid):
        x, y = can[pid]
        return 5 + 90 * (x - x0) / (x1 - x0), 5 + 90 * (y - y0) / (y1 - y0)

    node = {pid: i + 1 for i, pid in enumerate(sk.ids)}
    parts = []
    for a, b in sk.edges:
        (ax, ay), (bx, by) = tr(a), tr(b)
        parts.append(f'<line x1="{ax:.2f}" y1="{ay:.2f}" x2="{bx:.2f}" y2="{by:.2f}" stroke="black" '
                     f'data-type="edge" data-node-from="{node[a]}" stroke-width="0.5" data-node-to="{node[b]}"></line>')
    for pid in sk.ids:
        x, y = tr(pid)
        parts.append(f'<circle r="0.75" cx="{x:.2f}" cy="{y:.2f}" stroke-width="0.1" data-type="element node" '
                     f'data-element-id="{node[pid]}" data-node-id="{node[pid]}" data-label-name="{cfg.point_label(pid)}"></circle>')
    return "".join(parts)


def skeleton_labels(cfg: LabConfig) -> list[dict]:
    tax = cfg.taxonomy
    out = [{
        "name": tax["face_label"], "type": "rectangle", "color": COLORS["face"],
        "attributes": [
            _select("role", tax["face_attributes"]["role"], "driver", False),
            {"name": "face_uid", "mutable": False, "input_type": "text", "default_value": "", "values": [""]},
        ],
    }]
    vr = tax["skeleton_attributes"]["visibility_reason"]
    for name, sk in cfg.skeletons.items():
        out.append({
            "name": name, "type": "skeleton", "color": COLORS.get(name, "#aaaaaa"),
            "attributes": [_select("visibility_reason", vr, "none", False)],
            "sublabels": [{"name": cfg.point_label(pid), "type": "points", "color": COLORS.get(name, "#aaaaaa"), "attributes": []}
                          for pid in sk.ids],
            "svg": _svg(cfg, name),
        })
    return out


def write_label_files(cfg: LabConfig) -> list[Path]:
    paths = []
    for key, fn in (("state_labels", state_labels), ("skeleton_labels", skeleton_labels)):
        p = cfg.resolve(cfg.get(f"cvat.{key}"))
        p.write_text(json.dumps(fn(cfg), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        paths.append(p)
    return paths
