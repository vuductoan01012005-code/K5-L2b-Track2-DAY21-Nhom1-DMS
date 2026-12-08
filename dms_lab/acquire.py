"""Real-media acquisition for the instructor demo (plan v1.2 §3.4.3).

Safety contract
- Only URLs from ``config/demo_sources.catalog.yaml`` on an allowed HTTPS host, and only for sources approved in the
  private ``<root>/acquisition/sources.approved.yaml`` (permission_ref, approved_by, expiry, allowed_actions, byte_budget).
- Default is dry-run: no payload bytes. ``--list-members`` reads only a zip central directory over HTTP Range, inside its
  own small budget. ``--apply`` streams to ``.part``, hashes SHA-256, sniffs content (HTML login pages are rejected),
  then renames atomically. A second run is a cache hit (by manifest + hash), not a new download.
- Zip members are fetched one by one over Range (server must answer 206 with a matching Content-Range; otherwise we stop,
  never falling back to a whole-archive GET). Members must be listed in the archive index, have safe relative names,
  not be symlinks, and pass size / compression-ratio limits.
- Form/login sources are never automated: the instructor downloads in a browser and imports with ``--from-local``.
- No credentials or signed URLs in args, logs or manifests (query strings are stripped before logging).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil
import stat
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable
from urllib.parse import urlsplit, urlunsplit

import yaml

from .config import REPO_ROOT

CATALOG = REPO_ROOT / "config" / "demo_sources.catalog.yaml"
STATUSES = ("OK", "CACHE_HIT", "BLOCKED_ACCESS", "BLOCKED_PERMISSION", "BLOCKED_BUDGET", "BLOCKED_MEDIA")
MANIFEST_COLS = ["source_id", "version", "source_file_id", "original_name", "private_path", "byte_count", "sha256",
                 "source_checksum", "bytes_downloaded", "acquisition_mode", "acquired_at", "status", "license", "permission_ref"]
INDEX_BUDGET = 256 * 1024          # bytes allowed for reading one zip central directory
RANGE_CHUNK = 8 * 1024 * 1024
MAX_RATIO = 200                    # zip-bomb guard: uncompressed / compressed
MEDIA_EXT = {".mp4", ".avi", ".mkv", ".mov", ".jpg", ".jpeg", ".png", ".xml", ".csv", ".json", ".txt"}


class AcqBlocked(Exception):
    def __init__(self, status: str, msg: str):
        assert status in STATUSES
        super().__init__(f"{status}: {msg}")
        self.status = status


# ---------------------------------------------------------------------------- config
def load_catalog(path: Path = CATALOG) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def acq_dir(root: Path) -> Path:
    return Path(root) / "acquisition"


def assert_private_root(root: Path) -> None:
    """Raw real media must never live inside a git work tree (student repo or any other)."""
    p = Path(root).resolve()
    for parent in (p, *p.parents):
        if (parent / ".git").exists():
            raise AcqBlocked("BLOCKED_PERMISSION", f"demo root {p} is inside git work tree {parent}; use ../instructor_private/demo")


def load_approved(root: Path) -> dict:
    p = acq_dir(root) / "sources.approved.yaml"
    if not p.exists():
        return {}
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("sources", {})


def approval(approved: dict, source_id: str, action: str, today: date | None = None) -> dict:
    a = approved.get(source_id)
    if not a:
        raise AcqBlocked("BLOCKED_PERMISSION", f"source '{source_id}' not in sources.approved.yaml")
    for k in ("permission_ref", "approved_by", "license"):
        if not str(a.get(k) or "").strip():
            raise AcqBlocked("BLOCKED_PERMISSION", f"source '{source_id}': missing {k}")
    exp = a.get("expiry")
    if exp:
        exp_d = exp if isinstance(exp, date) else date.fromisoformat(str(exp))
        if exp_d < (today or date.today()):
            raise AcqBlocked("BLOCKED_PERMISSION", f"source '{source_id}': approval expired {exp_d}")
    if action not in (a.get("allowed_actions") or []):
        raise AcqBlocked("BLOCKED_PERMISSION", f"source '{source_id}': action '{action}' not allowed ({a.get('allowed_actions')})")
    return a


def redact(url: str) -> str:
    s = urlsplit(url)
    return urlunsplit((s.scheme, s.hostname or "", s.path, "", ""))


def check_url(src: dict, url: str) -> None:
    s = urlsplit(url)
    if s.scheme != "https":
        raise AcqBlocked("BLOCKED_PERMISSION", f"refusing non-HTTPS URL {redact(url)}")
    if s.username or s.password:
        raise AcqBlocked("BLOCKED_PERMISSION", "credentials embedded in URL are not allowed")
    if s.hostname not in (src.get("allowed_hosts") or []):
        raise AcqBlocked("BLOCKED_PERMISSION", f"host {s.hostname} not in catalog allowed_hosts")
    if url not in [f["url"] for f in (src.get("files") or {}).values()]:
        raise AcqBlocked("BLOCKED_PERMISSION", f"URL {redact(url)} not in source catalog")


# ---------------------------------------------------------------------------- byte accounting
class ByteBudget:
    def __init__(self, limit: int, label: str = "download"):
        self.limit, self.used, self.label = int(limit), 0, label

    def remaining(self) -> int:
        return self.limit - self.used

    def charge(self, n: int) -> None:
        if self.used + n > self.limit:
            raise AcqBlocked("BLOCKED_BUDGET", f"{self.label} budget {self.limit} bytes would be exceeded "
                                               f"(used {self.used}, next {n})")
        self.used += n


def _session():
    import requests
    s = requests.Session()
    s.headers["User-Agent"] = "dms-lab-demo-acquire/1.2"
    return s


def head_info(session, url: str) -> dict:
    r = session.head(url, allow_redirects=True, timeout=30)
    if r.status_code >= 400:
        raise AcqBlocked("BLOCKED_ACCESS", f"HEAD {redact(url)} -> HTTP {r.status_code}")
    h = {k.lower(): v for k, v in r.headers.items()}
    if "html" in h.get("content-type", ""):
        raise AcqBlocked("BLOCKED_ACCESS", f"{redact(url)} serves HTML (login/error page?), not a file")
    size = int(h["content-length"]) if h.get("content-length", "").isdigit() else None
    return {"status": r.status_code, "content_type": h.get("content-type"), "size": size,
            "accept_ranges": h.get("accept-ranges"), "final_url": redact(getattr(r, "url", url))}


class RangeFile(io.RawIOBase):
    """Seekable read-only view of a remote file. Every read is an HTTP Range request charged to ``budget``."""
    _CR = re.compile(r"bytes (\d+)-(\d+)/(\d+)")

    def __init__(self, session, url: str, size: int, budget: ByteBudget):
        super().__init__()
        self.session, self.url, self.size, self.budget, self.pos, self.requests = session, url, size, budget, 0, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else (self.pos + off if whence == 1 else self.size + off)
        return self.pos

    def readinto(self, b):
        if self.pos >= self.size:
            return 0
        end = min(self.pos + len(b), self.size) - 1
        want = end - self.pos + 1
        self.budget.charge(want)
        r = self.session.get(self.url, headers={"Range": f"bytes={self.pos}-{end}"}, timeout=120)
        self.requests += 1
        cr = self._CR.match(r.headers.get("Content-Range", "") or r.headers.get("content-range", ""))
        if r.status_code != 206 or not cr or int(cr.group(1)) != self.pos or int(cr.group(3)) != self.size:
            raise AcqBlocked("BLOCKED_ACCESS", f"server did not honour Range (HTTP {r.status_code}, "
                                               f"Content-Range={r.headers.get('Content-Range')}) — not falling back to a full GET")
        data = r.content
        if len(data) != want:
            raise AcqBlocked("BLOCKED_MEDIA", f"short Range read {len(data)} != {want}")
        b[:want] = data
        self.pos += want
        return want


def _member_ok(info: zipfile.ZipInfo) -> str | None:
    name = info.filename
    p = PurePosixPath(name)
    if name.startswith("/") or "\\" in name or ".." in p.parts or re.match(r"^[A-Za-z]:", name):
        return "unsafe path"
    if stat.S_ISLNK(info.external_attr >> 16):
        return "symlink"
    if info.compress_size and info.file_size / max(info.compress_size, 1) > MAX_RATIO:
        return "compression ratio too high (zip bomb?)"
    return None


def list_members(session, url: str, budget: ByteBudget | None = None) -> dict:
    hi = head_info(session, url)
    if hi["size"] is None:
        raise AcqBlocked("BLOCKED_ACCESS", f"{redact(url)}: no Content-Length; refusing to read index blindly")
    budget = budget or ByteBudget(INDEX_BUDGET, "index")
    rf = RangeFile(session, url, hi["size"], budget)
    with zipfile.ZipFile(io.BufferedReader(rf, buffer_size=64 * 1024)) as z:
        members = [{"name": i.filename, "size": i.file_size, "compressed": i.compress_size, "method": i.compress_type,
                    "crc": f"{i.CRC:08x}", "unsafe": _member_ok(i)} for i in z.infolist() if not i.is_dir()]
    return {"url": redact(url), "archive_size": hi["size"], "members": members, "index_bytes": budget.used,
            "requests": rf.requests, "listed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


# ---------------------------------------------------------------------------- content checks
def sniff(head: bytes) -> str:
    h = head.lstrip()[:64].lower()
    if h.startswith(b"<!doctype html") or h.startswith(b"<html") or b"<html" in h:
        return "html"
    if head[4:8] == b"ftyp":
        return "mp4"
    if head[:4] == b"PK\x03\x04":
        return "zip"
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:4] == b"RIFF":
        return "avi"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "mkv"
    if h.startswith(b"<?xml"):
        return "xml"
    if h[:1] in (b"{", b"["):
        return "json"
    try:
        head.decode("utf-8")
        return "text"
    except UnicodeDecodeError:
        return "binary"


def expected_kind(name: str) -> set[str]:
    ext = Path(name).suffix.lower()
    return {".mp4": {"mp4"}, ".mov": {"mp4"}, ".avi": {"avi"}, ".mkv": {"mkv"}, ".jpg": {"jpeg"}, ".jpeg": {"jpeg"},
            ".png": {"png"}, ".zip": {"zip"}, ".xml": {"xml", "text"}, ".csv": {"text"}, ".json": {"json", "text"},
            ".txt": {"text"}}.get(ext, {"binary", "text"})


def _stream_to(dest: Path, chunks: Iterable[bytes], name: str, max_bytes: int | None = None) -> tuple[int, str]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    h, n, first = hashlib.sha256(), 0, b""
    try:
        with open(part, "wb") as f:
            for ch in chunks:
                if not ch:
                    continue
                if len(first) < 64:
                    first += ch[:64 - len(first)]
                    kind = sniff(first) if len(first) >= 12 else None
                    if kind == "html":
                        raise AcqBlocked("BLOCKED_MEDIA", f"{name}: payload is HTML (login/error page), not media")
                n += len(ch)
                if max_bytes is not None and n > max_bytes:
                    raise AcqBlocked("BLOCKED_BUDGET", f"{name}: exceeded {max_bytes} bytes while streaming")
                h.update(ch)
                f.write(ch)
        kind = sniff(first)
        if kind not in expected_kind(name):
            raise AcqBlocked("BLOCKED_MEDIA", f"{name}: content looks like '{kind}', expected {sorted(expected_kind(name))}")
        os.replace(part, dest)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return n, h.hexdigest()


def fetch_member(session, url: str, member: str, dest: Path, budget: ByteBudget, index: dict | None = None) -> dict:
    hi = head_info(session, url)
    rf = RangeFile(session, url, hi["size"], budget)
    with zipfile.ZipFile(io.BufferedReader(rf, buffer_size=RANGE_CHUNK)) as z:
        try:
            info = z.getinfo(member)
        except KeyError:
            raise AcqBlocked("BLOCKED_MEDIA", f"member {member} not in archive index") from None
        bad = _member_ok(info)
        if bad:
            raise AcqBlocked("BLOCKED_MEDIA", f"member {member}: {bad}")
        if info.compress_size > budget.remaining():
            raise AcqBlocked("BLOCKED_BUDGET", f"member {member} is {info.compress_size} bytes; budget left {budget.remaining()}")
        before = budget.used

        def chunks():
            with z.open(info) as src:
                while True:
                    ch = src.read(RANGE_CHUNK)
                    if not ch:
                        return
                    yield ch
        n, sha = _stream_to(dest, chunks(), member, max_bytes=info.file_size)
        if n != info.file_size:
            raise AcqBlocked("BLOCKED_MEDIA", f"member {member}: wrote {n} bytes, index says {info.file_size}")
        return {"bytes": n, "sha256": sha, "bytes_downloaded": budget.used - before, "crc": f"{info.CRC:08x}",
                "requests": rf.requests}


def fetch_whole(session, url: str, dest: Path, budget: ByteBudget) -> dict:
    hi = head_info(session, url)
    if hi["size"] is None:
        raise AcqBlocked("BLOCKED_BUDGET", f"{redact(url)}: unknown size; refusing whole-file GET")
    budget.charge(hi["size"])
    r = session.get(url, stream=True, timeout=300)
    if r.status_code != 200:
        raise AcqBlocked("BLOCKED_ACCESS", f"GET {redact(url)} -> HTTP {r.status_code}")
    n, sha = _stream_to(dest, r.iter_content(1 << 20), Path(urlsplit(url).path).name, max_bytes=hi["size"])
    if n != hi["size"]:
        raise AcqBlocked("BLOCKED_MEDIA", f"{redact(url)}: got {n} bytes, Content-Length {hi['size']}")
    return {"bytes": n, "sha256": sha, "bytes_downloaded": n}


def safe_extract(zip_path: Path, members: list[str], out_dir: Path, max_total: int) -> list[Path]:
    """Extract only allow-listed members from a local zip (no traversal, symlinks or bombs)."""
    out, total = [], 0
    with zipfile.ZipFile(zip_path) as z:
        for m in members:
            info = z.getinfo(m)
            bad = _member_ok(info)
            if bad:
                raise AcqBlocked("BLOCKED_MEDIA", f"{zip_path.name}:{m}: {bad}")
            total += info.file_size
            if total > max_total:
                raise AcqBlocked("BLOCKED_BUDGET", f"extracting {m} exceeds {max_total} bytes")
            dest = out_dir / PurePosixPath(m).name
            with z.open(info) as src:
                _stream_to(dest, iter(lambda: src.read(1 << 20), b""), m, max_bytes=info.file_size)
            out.append(dest)
    return out


# ---------------------------------------------------------------------------- manifest / cache
def read_manifest(root: Path) -> list[dict]:
    p = acq_dir(root) / "download_manifest.csv"
    if not p.exists():
        return []
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_manifest(root: Path, rows: list[dict]) -> None:
    p = acq_dir(root) / "download_manifest.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_COLS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    os.replace(tmp, p)


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def cache_hit(root: Path, rows: list[dict], source_file_id: str) -> dict | None:
    for r in rows:
        if r["source_file_id"] == source_file_id and r["status"] in ("OK", "CACHE_HIT"):
            p = Path(root) / r["private_path"]
            if p.exists() and p.stat().st_size == int(r["byte_count"]) and _sha(p) == r["sha256"]:
                return r
    return None


def _upsert(rows: list[dict], new: dict) -> list[dict]:
    return [r for r in rows if r["source_file_id"] != new["source_file_id"]] + [new]


def _report(root: Path, entry: dict) -> Path:
    p = acq_dir(root) / "acquisition_report.json"
    rep = json.loads(p.read_text()) if p.exists() else {"runs": []}
    rep["runs"].append(entry)
    tot = {"bytes_downloaded": 0, "cache_hits": 0}
    for run in rep["runs"]:
        tot["bytes_downloaded"] += int(run.get("bytes_downloaded", 0))
        tot["cache_hits"] += int(run.get("cache_hits", 0))
    rep["totals"] = tot
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rep, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def _disk_ok(path: Path, need: int, margin: int = 2 << 30) -> None:
    path.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(path).free
    if free < need + margin:
        raise AcqBlocked("BLOCKED_BUDGET", f"not enough disk: need {need} + {margin} margin, free {free}")


# ---------------------------------------------------------------------------- local import
def import_local(root: Path, source_id: str, src: Path, appr: dict, catalog_src: dict, log=print) -> list[dict]:
    """Register already-downloaded / class-provided files. Bytes are hard-linked (or copied) into raw/, never changed."""
    src = Path(src).resolve()
    if not src.exists():
        raise AcqBlocked("BLOCKED_MEDIA", f"--from-local path {src} does not exist")
    files = [src] if src.is_file() else sorted(p for p in src.rglob("*") if p.is_file() and p.suffix.lower() in MEDIA_EXT)
    if not files:
        raise AcqBlocked("BLOCKED_MEDIA", f"no media files under {src}")
    raw = acq_dir(root) / "raw" / source_id
    rows = read_manifest(root)
    out, hits = [], 0
    base = src if src.is_dir() else src.parent
    for f in files:
        rel = f.relative_to(base).as_posix()
        sfid = f"{source_id}/{rel}"
        hit = cache_hit(root, rows, sfid)
        if hit:
            hits += 1
            out.append(hit)
            continue
        with open(f, "rb") as h:
            kind = sniff(h.read(64))
        if kind == "html" or kind not in expected_kind(f.name):
            raise AcqBlocked("BLOCKED_MEDIA", f"{rel}: content '{kind}' does not match extension")
        dest = raw / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            dest.unlink()
        try:
            os.link(f, dest)
        except OSError:
            shutil.copy2(f, dest)
        sha = _sha(dest)
        if sha != _sha(f):
            raise AcqBlocked("BLOCKED_MEDIA", f"{rel}: hash changed during import")
        row = {"source_id": source_id, "version": catalog_src.get("version", ""), "source_file_id": sfid, "original_name": f.name,
               "private_path": dest.relative_to(root).as_posix(), "byte_count": dest.stat().st_size, "sha256": sha,
               "source_checksum": "", "bytes_downloaded": 0, "acquisition_mode": "approved_local",
               "acquired_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "status": "OK",
               "license": appr.get("license"), "permission_ref": appr.get("permission_ref")}
        rows = _upsert(rows, row)
        out.append(row)
    write_manifest(root, rows)
    log(f"imported {len(out) - hits} file(s), {hits} cache hit(s) from {src} -> {raw}")
    return out


# ---------------------------------------------------------------------------- entry point
def acquire(root: Path, source: str, *, apply: bool = False, from_local: Path | None = None, list_only: bool = False,
            selection: Path | None = None, max_download_mib: int = 1024, session=None, catalog: dict | None = None,
            log=print, today: date | None = None) -> dict:
    root = Path(root)
    assert_private_root(root)
    cat = catalog or load_catalog()
    src = cat["sources"].get(source)
    if not src:
        raise AcqBlocked("BLOCKED_PERMISSION", f"unknown source '{source}' (catalog: {sorted(cat['sources'])})")
    approved = load_approved(root)
    run: dict[str, Any] = {"source": source, "mode": "apply" if apply else "dry-run",
                           "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           "bytes_downloaded": 0, "cache_hits": 0, "files": [], "status": "OK", "blocker": None}
    try:
        if from_local:
            appr = approval(approved, source, "import" if src.get("access") == "local" else "download", today)
            if not apply:
                n = sum(1 for p in Path(from_local).rglob("*") if p.is_file() and p.suffix.lower() in MEDIA_EXT) \
                    if Path(from_local).is_dir() else 1
                log(f"[DRY-RUN] would import {n} file(s) from {from_local} (approval {appr['permission_ref']})")
                run["files"] = [{"would_import": n}]
            else:
                rows = import_local(root, source, Path(from_local), appr, src, log)
                run["files"] = [{"source_file_id": r["source_file_id"], "sha256": r["sha256"], "bytes": int(r["byte_count"])} for r in rows]
                run["acquisition_mode"] = "approved_local"
            return run
        access = src.get("access")
        if access in ("form", "login"):
            raise AcqBlocked("BLOCKED_ACCESS", f"{source} needs a {access} at {src.get('form') or src.get('homepage')} — the "
                                                "instructor must do it in a browser, then run with --from-local <dir>")
        if access == "local":
            raise AcqBlocked("BLOCKED_ACCESS", f"{source} is a local source: use --from-local <dir>")
        session = session or _session()
        sel = yaml.safe_load(Path(selection).read_text(encoding="utf-8")) if selection else {}
        wanted = [d for d in (sel.get("downloads") or []) if d.get("source") == source]
        idx_dir = acq_dir(root) / "index"
        if list_only:
            appr = approval(approved, source, "inventory", today)
            for fid, f in (src.get("files") or {}).items():
                check_url(src, f["url"])
                if f.get("kind") != "zip":
                    continue
                if wanted and fid not in {d["file"] for d in wanted}:
                    continue
                idx = list_members(session, f["url"])
                idx_dir.mkdir(parents=True, exist_ok=True)
                (idx_dir / f"{source}__{fid}.json").write_text(json.dumps(idx, indent=1) + "\n", encoding="utf-8")
                run["files"].append({"file": fid, "archive_size": idx["archive_size"], "members": len(idx["members"]),
                                     "index_bytes": idx["index_bytes"]})
                vids = sorted((m for m in idx["members"] if m["name"].lower().endswith((".mp4", ".avi"))), key=lambda m: m["size"])
                log(f"{fid}: {len(idx['members'])} members, archive {idx['archive_size'] / 2**20:.0f} MiB, index read "
                    f"{idx['index_bytes']} B in {idx['requests']} request(s); smallest videos: "
                    + ", ".join(f"{m['name']} ({m['size'] / 2**20:.0f} MiB)" for m in vids[:3]))
            return run
        if not wanted:
            raise AcqBlocked("BLOCKED_MEDIA", f"no downloads for '{source}' in selection {selection}")
        appr = approval(approved, source, "download", today)
        limit = min(max_download_mib << 20, int(appr.get("byte_budget") or (max_download_mib << 20)))
        budget = ByteBudget(limit)
        rows = read_manifest(root)
        plan = []
        for d in wanted:
            f = src["files"][d["file"]]
            check_url(src, f["url"])
            sfid = d.get("source_file_id") or (f"{source}/{d['member']}" if d.get("member") else f"{source}/{d['file']}.zip")
            hit = cache_hit(root, rows, sfid)
            size = None
            if d.get("member"):
                ip = idx_dir / f"{source}__{d['file']}.json"
                if ip.exists():
                    m = next((m for m in json.loads(ip.read_text())["members"] if m["name"] == d["member"]), None)
                    if m is None:
                        raise AcqBlocked("BLOCKED_MEDIA", f"member {d['member']} not in saved index {ip.name}")
                    size = m["compressed"]
            elif not hit:
                size = head_info(session, f["url"])["size"]  # metadata only
            plan.append((d, f, sfid, hit, size))
        est = sum(s or 0 for (_, _, _, hit, s) in plan if not hit)
        for d, f, sfid, hit, size in plan:
            log(f"{'[CACHE]' if hit else ('[GET]' if apply else '[DRY-RUN]')} {sfid} "
                f"{'' if size is None else f'{size / 2**20:.1f} MiB'} from {redact(f['url'])}")
        if est > limit:
            raise AcqBlocked("BLOCKED_BUDGET", f"selection needs ~{est} bytes > budget {limit}")
        if not apply:
            run["files"] = [{"source_file_id": sfid, "cache_hit": bool(hit), "estimated_bytes": size} for (_, _, sfid, hit, size) in plan]
            log(f"dry-run: estimated {est / 2**20:.1f} MiB of {limit / 2**20:.0f} MiB budget; nothing downloaded")
            return run
        raw = acq_dir(root) / "raw" / source
        _disk_ok(raw, est)
        for d, f, sfid, hit, size in plan:
            if hit:
                run["cache_hits"] += 1
                run["files"].append({"source_file_id": sfid, "status": "CACHE_HIT", "sha256": hit["sha256"]})
                continue
            name = PurePosixPath(d["member"]).name if d.get("member") else Path(urlsplit(f["url"]).path).name
            dest = raw / (PurePosixPath(d["member"]).as_posix() if d.get("member") else name)
            res = fetch_member(session, f["url"], d["member"], dest, budget) if d.get("member") else fetch_whole(session, f["url"], dest, budget)
            row = {"source_id": source, "version": cat.get("checked_on", ""), "source_file_id": sfid, "original_name": name,
                   "private_path": dest.relative_to(root).as_posix(), "byte_count": res["bytes"], "sha256": res["sha256"],
                   "source_checksum": f"crc32:{res['crc']}" if res.get("crc") else "", "bytes_downloaded": res["bytes_downloaded"],
                   "acquisition_mode": "http_range_member" if d.get("member") else "http_get",
                   "acquired_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "status": "OK",
                   "license": appr["license"], "permission_ref": appr["permission_ref"]}
            rows = _upsert(rows, row)
            write_manifest(root, rows)
            run["files"].append({"source_file_id": sfid, "status": "OK", "bytes": res["bytes"], "sha256": res["sha256"],
                                 "url": redact(f["url"])})
            log(f"  ok {sfid}: {res['bytes']} B, sha256 {res['sha256'][:16]}..., transferred {res['bytes_downloaded']} B")
        run["bytes_downloaded"] = budget.used
        return run
    except AcqBlocked as e:
        run["status"], run["blocker"] = e.status, str(e)
        log(str(e))
        return run
    finally:
        run["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if apply or list_only:
            _report(root, run)
