"""preflight: read-only environment / schema / manifest / media / CVAT checks. Exit 0 only when no FAIL."""
from __future__ import annotations

import importlib
import json
import shutil
import sys
from pathlib import Path

from .config import LabConfig
from .cvat_labels import skeleton_labels, state_labels

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
TESTED_CVAT = ("2.75",)


def _chk(results, name, status, detail=""):
    results.append({"check": name, "status": status, "detail": detail})


def run_preflight(cfg: LabConfig, *, cvat: str = "auto", manifest_dir: Path | None = None, prepared: Path | None = None) -> list[dict]:
    r: list[dict] = []
    v = sys.version_info
    _chk(r, "python>=3.10", PASS if v >= (3, 10) else FAIL, sys.version.split()[0])
    for mod, req in (("yaml", True), ("defusedxml", True), ("numpy", True), ("requests", True), ("cv2", False)):
        try:
            importlib.import_module(mod)
            _chk(r, f"import {mod}", PASS)
        except Exception as e:
            _chk(r, f"import {mod}", FAIL if req else WARN, f"{e} (cv2 only needed to render synthetic media)" if not req else str(e))
    for tool in ("ffmpeg", "ffprobe"):
        _chk(r, tool, PASS if shutil.which(tool) else WARN, shutil.which(tool) or "not found: needed for prepare/probe only")
    # schema
    tax = cfg.taxonomy
    bad = [f for f, d in tax["defaults"].items() if f in tax.get("state_fields", {}) and d not in tax["state_fields"][f]]
    bad += [f for f, d in tax["defaults"].items() if f in tax.get("event_fields", {}) and d not in tax["event_fields"][f]]
    _chk(r, "taxonomy defaults in enums", PASS if not bad else FAIL, ",".join(bad))
    _chk(r, "skeleton 50 IDs / 7 skeletons", PASS if len(cfg.skeletons) == 7 and cfg.all_point_ids == list(range(50)) else FAIL,
         f"{len(cfg.skeletons)} skeletons")
    for key, fn in (("state_labels", state_labels), ("skeleton_labels", skeleton_labels)):
        p = cfg.resolve(cfg.get(f"cvat.{key}"))
        ok = p.exists() and json.loads(p.read_text(encoding="utf-8")) == fn(cfg)
        _chk(r, f"{p.name} in sync with YAML", PASS if ok else FAIL, "" if ok else "run: python -m dms_lab labels")
    m = cfg.raw["media"]
    cfr_ok = int(m["fps_num"]) == 30 and int(m["fps_den"]) == 1 and int(m.get("frame_step", 1)) == 1 and m.get("require_cfr", True)
    _chk(r, "media CFR 30/1, frame_step 1", PASS if cfr_ok else FAIL,
         "" if cfr_ok else f"fps {m['fps_num']}/{m['fps_den']} step {m.get('frame_step')}: baseline adapter supports only CFR30/step1")
    # manifest
    md = Path(manifest_dir) if manifest_dir else cfg.resolve(cfg.get("paths.manifests"))
    if (md / "clips.csv").exists():
        from .manifests import load_manifest
        try:
            man = load_manifest(md)
            _chk(r, f"manifest {md.name}", PASS if not man.errors else FAIL, "; ".join(man.errors[:5]))
            for cid, c in man.clips.items():
                if c["source_uri"].startswith("stills:"):
                    from .media import sha256_file
                    pr0 = Path(prepared) if prepared else cfg.resolve(cfg.get("paths.prepared"))
                    imgs = [x for x in man.frame_map if x["clip_id"] == cid and x.get("image_name")]
                    ok = len(imgs) == int(c["frame_count"]) and all((pr0 / "anchors" / x["image_name"]).exists() for x in imgs)
                    _chk(r, f"stills {cid}: {len(imgs)} still image(s) present", PASS if ok else FAIL)
                    continue
                dur = int(c["frame_count"]) * int(c["fps_den"]) / int(c["fps_num"])
                lo, hi = m.get("min_duration_s", 12), m.get("max_duration_s", 20)
                _chk(r, f"clip {cid} duration {dur:.2f}s", PASS if lo <= dur <= hi else FAIL, f"expected {lo}-{hi}s")
            pr = Path(prepared) if prepared else cfg.resolve(cfg.get("paths.prepared"))
            for cid in man.clips:
                if man.clips[cid]["source_uri"].startswith("stills:"):
                    continue
                sc = pr / f"{cid}.prepared.json"
                if sc.exists():
                    d = json.loads(sc.read_text())
                    _chk(r, f"prepared {cid} CFR/frame count", PASS if d.get("cfr_ok") else FAIL, json.dumps(d.get("probe", {}))[:160])
                else:
                    _chk(r, f"prepared {cid}", WARN, f"not prepared yet ({sc})")
        except Exception as e:
            _chk(r, f"manifest {md}", FAIL, str(e))
    else:
        _chk(r, "manifest", WARN, f"{md}/clips.csv not found (ok before your group package arrives)")
    free = shutil.disk_usage(str(cfg.resolve("."))).free / 2**30
    _chk(r, "disk free >= 1 GiB", PASS if free >= 1 else FAIL, f"{free:.1f} GiB")
    # CVAT
    if cvat != "off":
        try:
            from .cvat_api import CvatClient
            c = CvatClient()
            ver = c.about()["version"]
            _chk(r, "CVAT reachable", PASS, f"{c.host} version {ver}")
            _chk(r, "CVAT version tested", PASS if ver.startswith(TESTED_CVAT) else WARN, f"tested on {TESTED_CVAT}; got {ver}")
            me = c.me()
            _chk(r, "CVAT auth", PASS, f"user ok (staff={me.get('is_staff')})")
            fm = c.formats()
            ex = {e["name"] for e in fm["exporters"]}
            im = {e["name"] for e in fm["importers"]}
            need = {cfg.get("cvat.video_export_format"), cfg.get("cvat.image_export_format")}
            _chk(r, "CVAT exporters", PASS if need <= ex else FAIL, ", ".join(sorted(need)))
            _chk(r, "CVAT importer CVAT 1.1", PASS if cfg.get("cvat.import_format") in im else FAIL)
        except Exception as e:
            _chk(r, "CVAT reachable", FAIL if cvat == "on" else WARN, f"{type(e).__name__}: {str(e)[:200]}")
    return r


def print_results(results: list[dict], out=print) -> int:
    for x in results:
        out(f"[{x['status']}] {x['check']}" + (f" — {x['detail']}" if x["detail"] else ""))
    fails = sum(1 for x in results if x["status"] == FAIL)
    warns = sum(1 for x in results if x["status"] == WARN)
    out(f"preflight: {len(results)} checks, {fails} FAIL, {warns} WARN")
    return 1 if fails else 0
