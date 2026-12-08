"""Acquisition safety (plan v1.2 R01) with a fake HTTP server: approvals, budget, Range, cache, HTML, zip safety."""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date

import pytest
import yaml

from dms_lab import acquire as A

MP4 = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40
HTML = b"<!DOCTYPE html><html><body>Please log in</body></html>" + b" " * 64


def _zip(members: dict[str, bytes]) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", compression=zipfile.ZIP_STORED) as z:
        for n, d in members.items():
            z.writestr(n, d)
    return b.getvalue()


class Resp:
    def __init__(self, status, content=b"", headers=None, url=""):
        self.status_code, self.content, self.headers, self.url = status, content, headers or {}, url

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]


class FakeSession:
    def __init__(self, files: dict[str, bytes], honour_range=True, content_type="application/zip"):
        self.files, self.honour_range, self.ct = files, honour_range, content_type
        self.gets = 0

    def head(self, url, allow_redirects=True, timeout=30):
        d = self.files[url]
        return Resp(200, b"", {"Content-Length": str(len(d)), "Content-Type": self.ct, "Accept-Ranges": "bytes"}, url)

    def get(self, url, headers=None, stream=False, timeout=60):
        self.gets += 1
        d = self.files[url]
        rng = (headers or {}).get("Range")
        if rng and self.honour_range:
            a, b = map(int, re.match(r"bytes=(\d+)-(\d+)", rng).groups())
            return Resp(206, d[a:b + 1], {"Content-Range": f"bytes {a}-{b}/{len(d)}"})
        return Resp(200, d, {"Content-Length": str(len(d))})


URL_ZIP = "https://data.example.org/archive.zip"
URL_MP4 = "https://data.example.org/clip.mp4"
URL_PAGE = "https://data.example.org/page.mp4"


def catalog():
    return {"checked_on": "test", "sources": {
        "demo_src": {"access": "direct", "allowed_hosts": ["data.example.org"], "license": "CC-BY",
                     "files": {"arch": {"url": URL_ZIP, "kind": "zip"}, "clip": {"url": URL_MP4, "kind": "file"},
                               "page": {"url": URL_PAGE, "kind": "file"}}},
        "form_src": {"access": "form", "form": "https://forms.example.org/x", "license": "CC-BY"},
        "local_src": {"access": "local", "license": "internal"}}}


def setup_root(tmp_path, approved=None, selection=None):
    root = tmp_path / "private" / "demo"
    (root / "acquisition").mkdir(parents=True)
    ap = approved if approved is not None else {"sources": {
        "demo_src": {"license": "CC-BY", "permission_ref": "perm-test-1", "approved_by": "tester", "expiry": "2099-01-01",
                     "allowed_actions": ["inventory", "download", "derive"], "byte_budget": 10_000_000},
        "local_src": {"license": "internal", "permission_ref": "perm-local", "approved_by": "tester",
                      "allowed_actions": ["import"]}}}
    (root / "acquisition" / "sources.approved.yaml").write_text(yaml.safe_dump(ap))
    sel = root / "acquisition" / "selection.yaml"
    sel.write_text(yaml.safe_dump(selection or {"downloads": [{"source": "demo_src", "file": "arch", "member": "vp1/run1.mp4"}]}))
    return root, sel


def files():
    return {URL_ZIP: _zip({"vp1/run1.mp4": MP4, "vp1/run1.json": b'{"a": 1}'}), URL_MP4: MP4, URL_PAGE: HTML}


def test_unapproved_source_is_blocked_without_network(tmp_path):
    root, sel = setup_root(tmp_path, approved={"sources": {}})
    s = FakeSession(files())
    r = A.acquire(root, "demo_src", apply=True, selection=sel, session=s, catalog=catalog(), log=lambda *_: None)
    assert r["status"] == "BLOCKED_PERMISSION" and s.gets == 0


def test_list_members_reads_only_index(tmp_path):
    root, sel = setup_root(tmp_path)
    s = FakeSession(files())
    r = A.acquire(root, "demo_src", list_only=True, selection=sel, session=s, catalog=catalog(), log=lambda *_: None)
    assert r["status"] == "OK" and r["files"][0]["members"] == 2
    assert not (root / "acquisition" / "raw").exists()  # no media written


def test_member_download_then_cache_hit(tmp_path):
    root, sel = setup_root(tmp_path)
    s = FakeSession(files())
    r = A.acquire(root, "demo_src", apply=True, selection=sel, session=s, catalog=catalog(), log=lambda *_: None)
    assert r["status"] == "OK", r
    f = root / "acquisition" / "raw" / "demo_src" / "vp1" / "run1.mp4"
    assert f.read_bytes() == MP4
    row = A.read_manifest(root)[0]
    assert row["sha256"] == A._sha(f) and row["permission_ref"] == "perm-test-1" and int(row["bytes_downloaded"]) > 0
    gets = s.gets
    r2 = A.acquire(root, "demo_src", apply=True, selection=sel, session=s, catalog=catalog(), log=lambda *_: None)
    assert r2["cache_hits"] == 1 and s.gets == gets  # no new payload request
    assert not list(f.parent.glob("*.part"))


def test_budget_exceeded_is_blocked(tmp_path):
    root, sel = setup_root(tmp_path)
    ap = yaml.safe_load((root / "acquisition" / "sources.approved.yaml").read_text())
    ap["sources"]["demo_src"]["byte_budget"] = 1000
    (root / "acquisition" / "sources.approved.yaml").write_text(yaml.safe_dump(ap))
    r = A.acquire(root, "demo_src", apply=True, selection=sel, session=FakeSession(files()), catalog=catalog(), log=lambda *_: None)
    assert r["status"] == "BLOCKED_BUDGET"
    assert not (root / "acquisition" / "raw" / "demo_src" / "vp1" / "run1.mp4").exists()


def test_server_ignoring_range_does_not_fall_back_to_full_get(tmp_path):
    root, sel = setup_root(tmp_path)
    r = A.acquire(root, "demo_src", list_only=True, selection=sel, session=FakeSession(files(), honour_range=False),
                  catalog=catalog(), log=lambda *_: None)
    assert r["status"] == "BLOCKED_ACCESS" and "Range" in r["blocker"]


def test_html_login_page_is_not_media(tmp_path):
    root, sel = setup_root(tmp_path, selection={"downloads": [{"source": "demo_src", "file": "page", "whole": True}]})
    r = A.acquire(root, "demo_src", apply=True, selection=sel, session=FakeSession(files(), content_type="video/mp4"),
                  catalog=catalog(), log=lambda *_: None)
    assert r["status"] == "BLOCKED_MEDIA"
    assert not list((root / "acquisition" / "raw").rglob("*.mp4*"))


def test_html_content_type_blocked_at_head(tmp_path):
    root, sel = setup_root(tmp_path, selection={"downloads": [{"source": "demo_src", "file": "clip", "whole": True}]})
    r = A.acquire(root, "demo_src", apply=True, selection=sel, session=FakeSession(files(), content_type="text/html"),
                  catalog=catalog(), log=lambda *_: None)
    assert r["status"] == "BLOCKED_ACCESS"


def test_whole_file_download_ok(tmp_path):
    root, sel = setup_root(tmp_path, selection={"downloads": [{"source": "demo_src", "file": "clip", "whole": True}]})
    r = A.acquire(root, "demo_src", apply=True, selection=sel, session=FakeSession(files(), content_type="video/mp4"),
                  catalog=catalog(), log=lambda *_: None)
    assert r["status"] == "OK" and r["bytes_downloaded"] == len(MP4)


@pytest.mark.parametrize("url", ["http://data.example.org/archive.zip", "https://evil.example.com/archive.zip",
                                 "https://user:pw@data.example.org/archive.zip", "https://data.example.org/other.zip"])
def test_url_must_be_https_catalogued_and_allowed(url):
    with pytest.raises(A.AcqBlocked) as e:
        A.check_url(catalog()["sources"]["demo_src"], url)
    assert e.value.status == "BLOCKED_PERMISSION"


def test_form_source_needs_manual_access(tmp_path):
    root, _ = setup_root(tmp_path)
    r = A.acquire(root, "form_src", apply=True, catalog=catalog(), log=lambda *_: None)
    assert r["status"] == "BLOCKED_ACCESS" and "--from-local" in r["blocker"]


def test_expired_or_missing_action_approval():
    ap = {"s": {"license": "x", "permission_ref": "p", "approved_by": "a", "expiry": "2020-01-01", "allowed_actions": ["download"]}}
    with pytest.raises(A.AcqBlocked):
        A.approval(ap, "s", "download", today=date(2026, 11, 30))
    ap["s"]["expiry"] = "2099-01-01"
    with pytest.raises(A.AcqBlocked):
        A.approval(ap, "s", "annotate", today=date(2026, 11, 30))
    assert A.approval(ap, "s", "download", today=date(2026, 11, 30))["permission_ref"] == "p"


def test_root_inside_git_repo_refused(tmp_path):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    root = tmp_path / "repo" / "demo"
    root.mkdir()
    r = None
    with pytest.raises(A.AcqBlocked) as e:
        r = A.acquire(root, "demo_src", catalog=catalog(), log=lambda *_: None)
    assert r is None and e.value.status == "BLOCKED_PERMISSION"


def test_import_local_hash_and_cache_and_fake_media(tmp_path):
    root, _ = setup_root(tmp_path)
    src = tmp_path / "browser_downloads"
    src.mkdir()
    (src / "a.mp4").write_bytes(MP4)
    r = A.acquire(root, "local_src", apply=True, from_local=src, catalog=catalog(), log=lambda *_: None)
    assert r["status"] == "OK" and r["files"][0]["sha256"] == A._sha(src / "a.mp4")
    row = A.read_manifest(root)[0]
    assert row["acquisition_mode"] == "approved_local" and row["bytes_downloaded"] == "0"
    r2 = A.acquire(root, "local_src", apply=True, from_local=src, catalog=catalog(), log=lambda *_: None)
    assert r2["status"] == "OK"
    (src / "b.mp4").write_bytes(HTML)
    r3 = A.acquire(root, "local_src", apply=True, from_local=src, catalog=catalog(), log=lambda *_: None)
    assert r3["status"] == "BLOCKED_MEDIA"


def test_unsafe_zip_members_rejected(tmp_path):
    for name in ("../escape.mp4", "/abs.mp4", "C:/win.mp4"):
        zi = zipfile.ZipInfo(name)
        assert A._member_ok(zi) == "unsafe path"
    link = zipfile.ZipInfo("ok/link.mp4")
    link.external_attr = (0o120777 << 16)
    assert A._member_ok(link) == "symlink"
    bomb = zipfile.ZipInfo("ok/bomb.bin")
    bomb.file_size, bomb.compress_size = 10_000_000, 10
    assert "ratio" in A._member_ok(bomb)


def test_redact_strips_tokens():
    assert A.redact("https://h.example.org/f.zip?token=SECRET#x") == "https://h.example.org/f.zip"
