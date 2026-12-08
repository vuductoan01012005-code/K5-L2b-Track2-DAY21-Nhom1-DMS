"""Offline writer for CVAT-1.1-style XML from a *symbolic* payload (see cvat_build.SymbolicIndex).

Used for synthetic fixtures and the offline demo fallback when no CVAT server is available.
Files produced here are marked ``<synthetic_fixture>true</synthetic_fixture>`` in <meta> and must
never be presented as a live CVAT round-trip. Layout mirrors what CVAT 2.75.1 exports
(dense per-frame boxes for tracks, frames omitted while outside, absolute task frames).
"""
from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr


def _attrs_xml(attrs: list[dict], indent: str) -> str:
    return "".join(f'{indent}<attribute name={quoteattr(a["spec_id"].split("/", 1)[1])}>{escape(str(a["value"]))}</attribute>\n' for a in attrs)


def _meta(kind: str, *, task_id: int, name: str, size: int, mode: str, segments: list[tuple[int, int, int]],
          job: tuple[int, int, int] | None, data_start: int = 0, frame_filter: str = "") -> str:
    seg = "".join(f"          <segment>\n            <id>{j}</id>\n            <start>{s}</start>\n            <stop>{e}</stop>\n          </segment>\n"
                  for j, s, e in segments)
    if job:
        jid, s, e = job
        head = f"    <job>\n      <id>{jid}</id>\n      <size>{e - s + 1}</size>\n      <mode>{mode}</mode>\n      <start_frame>{s}</start_frame>\n      <stop_frame>{e}</stop_frame>\n"
        tail = "    </job>\n"
    else:
        head = (f"    <task>\n      <id>{task_id}</id>\n      <name>{escape(name)}</name>\n      <size>{size}</size>\n      <mode>{mode}</mode>\n"
                f"      <start_frame>{data_start}</start_frame>\n      <stop_frame>{data_start + size - 1}</stop_frame>\n")
        tail = "    </task>\n"
    return (f"  <meta>\n{head}      <frame_filter>{escape(frame_filter)}</frame_filter>\n      <segments>\n{seg}      </segments>\n{tail}"
            f"    <synthetic_fixture>true</synthetic_fixture>\n  </meta>\n")


def video_xml(payload: dict, *, task_id: int, name: str, size: int, segments=None, job=None, data_start: int = 0,
              frame_filter: str = "", dense: bool = True, drop_frames: set[int] | None = None) -> str:
    segments = segments or [(task_id * 10, 0, size - 1)]
    lo, hi = (job[1], job[2]) if job else (0, size - 1)
    drop_frames = drop_frames or set()
    out = ['<?xml version="1.0" encoding="utf-8"?>\n<annotations>\n  <version>1.1</version>\n',
           _meta("video", task_id=task_id, name=name, size=size, mode="interpolation", segments=segments, job=job,
                 data_start=data_start, frame_filter=frame_filter)]
    for tid, t in enumerate(payload.get("tracks", [])):
        out.append(f'  <track id="{tid}" label={quoteattr(t["label_id"])} source="manual">\n')
        keys = {sh["frame"]: sh for sh in t["shapes"]}
        imm = t.get("attributes", [])
        first = min(keys)
        cur = None
        for f in range(first, hi + 1):
            if f in keys:
                cur = keys[f]
                kf = 1
            elif not dense:
                continue
            else:
                kf = 0
            if f < lo or f in drop_frames:
                continue
            if cur["outside"] and not kf:
                continue
            x1, y1, x2, y2 = cur["points"]
            attrs = "" if cur["outside"] else _attrs_xml(cur["attributes"] + imm, "      ")
            out.append(f'    <box frame="{f}" keyframe="{kf}" outside="{int(cur["outside"])}" occluded="0" xtl="{x1:.2f}" ytl="{y1:.2f}" '
                       f'xbr="{x2:.2f}" ybr="{y2:.2f}" z_order="0">\n{attrs}    </box>\n')
        out.append("  </track>\n")
    out.append("</annotations>\n")
    return "".join(out)


def images_xml(payload: dict, *, task_id: int, name: str, frame_names: list[str], width: int = 640, height: int = 480,
               segments=None, sizes: list[tuple[int, int]] | None = None) -> str:
    size = len(frame_names)
    segments = segments or [(task_id * 10, 0, size - 1)]
    out = ['<?xml version="1.0" encoding="utf-8"?>\n<annotations>\n  <version>1.1</version>\n',
           _meta("images", task_id=task_id, name=name, size=size, mode="annotation", segments=segments, job=None)]
    by_frame: dict[int, list[dict]] = {}
    for s in payload.get("shapes", []):
        by_frame.setdefault(s["frame"], []).append(s)
    for f, img in enumerate(frame_names):
        w, h = sizes[f] if sizes else (width, height)
        out.append(f'  <image id="{f}" name={quoteattr(img)} width="{w}" height="{h}">\n')
        for s in by_frame.get(f, []):
            g = s.get("group", 0)
            gattr = f' group_id="{g}"' if g else ""
            if s["type"] == "rectangle":
                x1, y1, x2, y2 = s["points"]
                out.append(f'    <box label={quoteattr(s["label_id"])} source="manual" occluded="0" xtl="{x1:.2f}" ytl="{y1:.2f}" '
                           f'xbr="{x2:.2f}" ybr="{y2:.2f}" z_order="0"{gattr}>\n{_attrs_xml(s.get("attributes", []), "      ")}    </box>\n')
            elif s["type"] == "skeleton":
                out.append(f'    <skeleton label={quoteattr(s["label_id"])} source="manual" z_order="0"{gattr}>\n')
                for e in s["elements"]:
                    sub = e["label_id"].split("/", 1)[1]
                    x, y = e["points"][:2]
                    xs = "nan" if x != x else f"{x:.2f}"
                    ys = "nan" if y != y else f"{y:.2f}"
                    out.append(f'      <points label={quoteattr(sub)} source="manual" outside="{int(e["outside"])}" '
                               f'occluded="{int(e["occluded"])}" points="{xs},{ys}">\n      </points>\n')
                out.append(_attrs_xml(s.get("attributes", []), "      "))
                out.append("    </skeleton>\n")
        out.append("  </image>\n")
    out.append("</annotations>\n")
    return "".join(out)
