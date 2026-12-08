"""Safe readers for CVAT exports: ``CVAT for video 1.1`` and ``CVAT for images 1.1`` (XML, or zip).

Safety: defusedxml parser; zip members with absolute paths / ``..`` / symlinks are rejected; only
``*.xml`` members are read (never images); size and compression-ratio limits stop zip bombs.
Facts verified on CVAT 2.75.1 (see README "Verified behaviour"):
- frame numbers in XML are absolute *task* frames, also in job exports (``<meta><job>`` start/stop);
- frames deleted in the task are simply absent (no explicit flag);
- track frames while ``outside`` are omitted after the outside keyframe;
- skeleton point ``outside="1"`` keeps (meaningless) coordinates.
"""
from __future__ import annotations

import hashlib
import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from defusedxml import ElementTree as ET

MAX_MEMBER_BYTES = 200 * 1024 * 1024
MAX_TOTAL_BYTES = 500 * 1024 * 1024
MAX_RATIO = 200


class ExportError(Exception):
    pass


@dataclass
class Box:
    frame: int
    keyframe: bool
    outside: bool
    occluded: bool
    xyxy: tuple[float, float, float, float]
    attrs: dict[str, str]


@dataclass
class Track:
    id: str
    label: str
    boxes: list[Box]
    attrs: dict[str, str] = field(default_factory=dict)   # immutable attrs (taken from boxes)


@dataclass
class Point:
    label: str
    x: float | None
    y: float | None
    outside: bool
    occluded: bool
    raw: str


@dataclass
class Shape:
    kind: str           # box | skeleton | other
    label: str
    group_id: int
    attrs: dict[str, str]
    xyxy: tuple | None = None
    points: list[Point] = field(default_factory=list)
    index: int = 0      # object index within image (source_object_id)


@dataclass
class Image:
    id: int
    name: str
    width: int
    height: int
    shapes: list[Shape]


@dataclass
class ParsedExport:
    source: str             # file name (and zip member)
    sha256: str
    kind: str               # video | images
    task_id: int | None
    task_name: str
    job_id: int | None
    size: int
    start_frame: int        # range covered by this export (task frames)
    stop_frame: int
    data_start_frame: int | None
    frame_filter: str
    segments: list[tuple[int, int, int]]   # (job_id, start, stop)
    tracks: list[Track] = field(default_factory=list)
    images: list[Image] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _safe_member(name: str) -> bool:
    n = name.replace("\\", "/")
    if n.startswith("/") or (len(n) > 1 and n[1] == ":"):
        return False
    return ".." not in PurePosixPath(n).parts


def read_export_files(path: Path) -> list[tuple[str, bytes]]:
    """Return [(source_name, xml_bytes)] from an .xml file, a .zip, or a directory of them."""
    path = Path(path)
    out: list[tuple[str, bytes]] = []
    if path.is_dir():
        for p in sorted(path.rglob("*")):
            if p.is_symlink():
                raise ExportError(f"refusing symlink in input: {p.name}")
            if p.suffix.lower() in (".xml", ".zip") and p.is_file():
                out.extend(read_export_files(p))
        return out
    if path.suffix.lower() == ".xml":
        if path.stat().st_size > MAX_MEMBER_BYTES:
            raise ExportError(f"{path.name}: XML too large")
        return [(path.name, path.read_bytes())]
    if path.suffix.lower() == ".zip":
        try:
            zf = zipfile.ZipFile(path)
        except zipfile.BadZipFile as e:
            raise ExportError(f"{path.name}: not a valid zip ({e})")
        total = 0
        with zf:
            for info in zf.infolist():
                if not _safe_member(info.filename):
                    raise ExportError(f"{path.name}: unsafe member path '{info.filename}' (path traversal) — rejected")
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ExportError(f"{path.name}: symlink member '{info.filename}' — rejected")
                if info.is_dir() or not info.filename.lower().endswith(".xml"):
                    continue   # never extract images/media
                if info.file_size > MAX_MEMBER_BYTES or (info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_RATIO):
                    raise ExportError(f"{path.name}: member '{info.filename}' exceeds size/ratio limits (zip bomb?)")
                total += info.file_size
                if total > MAX_TOTAL_BYTES:
                    raise ExportError(f"{path.name}: archive too large")
                out.append((f"{path.name}!{info.filename}", zf.read(info)))
        if not out:
            raise ExportError(f"{path.name}: no annotations.xml inside zip")
        return out
    raise ExportError(f"unsupported input {path.name} (expected .xml, .zip or directory)")


def _int(el, tag, default=None):
    if el is None:
        return default
    x = el.find(tag)
    if x is None or x.text is None or x.text.strip() == "":
        return default
    return int(x.text.strip())


def _txt(el, tag, default=""):
    if el is None:
        return default
    x = el.find(tag)
    return (x.text or "").strip() if x is not None else default


def _float(s: str) -> float:
    return float(s)


def parse_xml(source: str, blob: bytes) -> ParsedExport:
    try:
        root = ET.fromstring(blob)
    except Exception as e:  # defusedxml raises on entities/DTD too
        raise ExportError(f"{source}: malformed or unsafe XML ({type(e).__name__}: {e})")
    if root.tag != "annotations":
        raise ExportError(f"{source}: root element is <{root.tag}>, expected <annotations>")
    version = _txt(root, "version")
    if version != "1.1":
        raise ExportError(f"{source}: unsupported CVAT XML version '{version}'")
    meta = root.find("meta")
    owner = None
    job_id = None
    if meta is not None and meta.find("task") is not None:
        owner = meta.find("task")
    elif meta is not None and meta.find("job") is not None:
        owner = meta.find("job")
        job_id = _int(owner, "id")
    elif meta is not None and meta.find("project") is not None:
        raise ExportError(f"{source}: project-level export not supported; export each task/job")
    task_id = _int(owner, "id") if owner is not None and job_id is None else None
    mode = _txt(owner, "mode")
    segs = []
    if owner is not None and owner.find("segments") is not None:
        for s in owner.find("segments"):
            segs.append((_int(s, "id"), _int(s, "start"), _int(s, "stop")))
    tracks = root.findall("track")
    images = root.findall("image")
    kind = "video" if (mode == "interpolation" or tracks) and not images else "images"
    size = _int(owner, "size", 0)
    pe = ParsedExport(
        source=source, sha256=hashlib.sha256(blob).hexdigest(), kind=kind, task_id=task_id,
        task_name=_txt(owner, "name"), job_id=job_id, size=size,
        start_frame=_int(owner, "start_frame", 0), stop_frame=_int(owner, "stop_frame", max(size - 1, 0)),
        data_start_frame=None, frame_filter=_txt(owner, "frame_filter"), segments=segs,
    )
    if job_id is None:
        # task export: XML start/stop are *data* (source video) frames; annotation frames are 0..size-1
        pe.data_start_frame = pe.start_frame
        pe.start_frame, pe.stop_frame = 0, size - 1
    for tr in tracks:
        boxes = []
        imm: dict[str, str] = {}
        for b in tr:
            if b.tag != "box":
                pe.warnings.append(f"track {tr.get('id')}: unsupported element <{b.tag}> ignored")
                continue
            attrs = {a.get("name"): (a.text or "").strip() for a in b.findall("attribute")}
            try:
                xy = tuple(_float(b.get(k)) for k in ("xtl", "ytl", "xbr", "ybr"))
            except (TypeError, ValueError):
                raise ExportError(f"{source}: track {tr.get('id')} frame {b.get('frame')} has invalid box coordinates")
            boxes.append(Box(int(b.get("frame")), b.get("keyframe") == "1", b.get("outside") == "1",
                             b.get("occluded") == "1", xy, attrs))
        boxes.sort(key=lambda x: x.frame)
        pe.tracks.append(Track(tr.get("id"), tr.get("label"), boxes, imm))
    for im in images:
        shapes = []
        for idx, el in enumerate(im):
            attrs = {a.get("name"): (a.text or "").strip() for a in el.findall("attribute")}
            gid = int(el.get("group_id") or 0)
            if el.tag == "box":
                xy = tuple(_float(el.get(k)) for k in ("xtl", "ytl", "xbr", "ybr"))
                shapes.append(Shape("box", el.get("label"), gid, attrs, xyxy=xy, index=idx))
            elif el.tag == "skeleton":
                pts = []
                for p in el.findall("points"):
                    raw = p.get("points") or ""
                    try:
                        xs = [float(v) for v in raw.replace(";", ",").split(",") if v != ""]
                        x, y = (xs[0], xs[1]) if len(xs) >= 2 else (None, None)
                    except ValueError:
                        x, y = float("nan"), float("nan")
                    pts.append(Point(p.get("label"), x, y, p.get("outside") == "1", p.get("occluded") == "1", raw))
                shapes.append(Shape("skeleton", el.get("label"), gid, attrs, points=pts, index=idx))
            elif el.tag in ("tag",):
                continue
            else:
                shapes.append(Shape("other", el.get("label"), gid, attrs, index=idx))
        pe.images.append(Image(int(im.get("id")), im.get("name"), int(im.get("width")), int(im.get("height")), shapes))
    return pe


def load_exports(path: Path) -> list[ParsedExport]:
    return [parse_xml(name, blob) for name, blob in read_export_files(path)]
