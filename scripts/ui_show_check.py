"""Show-style demo check (gate D04): open every cued job/frame in the real CVAT web UI and save a screenshot deck.

The Day 21 demo is shown, not annotated live: the instructor walks through finished annotations (class start
checkpoint, default ``review_ready``), runs export -> normalize -> check -> report, shows the QC-01 fix, and students do
the hands-on UI work themselves (STUDENT_LAB.md section 5.1). This script proves that what the instructor will open
actually opens:

1. reset the demo to the class start checkpoint (backup first, allowlisted ``day21-demo*`` tasks only);
2. log in (CVAT_USER / CVAT_PASSWORD from env or .env; never printed);
3. open every landmark frame and every VID-01 cue frame from the cue sheet via deep link, check that the frame
   selector shows the requested frame and that the job has annotations, screenshot each;
4. read the QC-01 field at the fix frame (expected ``false`` = seeded mistake), switch to checkpoint ``corrected``
   and read it again (expected ``true``);
5. write ``runs/<tag>-ui-show/show.json`` + ``index.html`` (screenshot deck = offline fallback for the show) and
   reset to the class start checkpoint. Read-only in the UI: nothing is saved from the browser.

python scripts/ui_show_check.py [--root ../instructor_private/demo] [--chrome "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dms_lab.config import load_config  # noqa: E402
from dms_lab.cvat_api import load_credentials  # noqa: E402
from dms_lab.demo import _tasks, demo_reset, now_tag, start_checkpoint  # noqa: E402
from dms_lab.manifests import load_manifest  # noqa: E402

DEFAULT_CUE = [(99, "blink starts (half)"), (150, "eyes_closed TRUE starts"), (164, "QC-01 seeded wrong end"),
               (165, "QC-01 fix frame"), (241, "eyes_closed FALSE (end+1)"), (305, "head down / gaze other: NOT phone"),
               (340, "phone event starts"), (410, "track outside 410-419"), (420, "mask: mouth occluded"),
               (450, "hand over right eye"), (466, "closure to clip end: pending")]


def login(pg, host: str, creds: dict) -> None:
    pg.goto(f"{host}/auth/login")
    pg.fill("#credential", creds["CVAT_USER"])
    pg.wait_for_timeout(400)
    if pg.locator("#password").count() == 0:
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(800)
    pg.fill("#password", creds["CVAT_PASSWORD"])
    pg.keyboard.press("Enter")
    pg.wait_for_timeout(3000)


def open_frame(pg, url: str, wait_ms: int) -> dict:
    pg.goto(url)
    pg.wait_for_timeout(wait_ms)
    shown = pg.locator(".cvat-player-frame-selector input, input.ant-input-number-input").first.input_value()
    objects = pg.locator(".cvat-objects-sidebar-state-item").count()
    return {"shown": str(shown), "objects": objects}


def read_field(pg, field: str) -> str:
    pg.get_by_text("DETAILS").first.click()
    pg.wait_for_timeout(800)
    w = pg.locator(".cvat-object-item-attribute-wrapper").filter(has_text=field).first
    txt = w.inner_text().replace("\n", " ")
    val = w.locator(".ant-select-selection-item").first
    return (val.inner_text().strip() if val.count() else txt)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT / "demo"), help="demo root (synthetic ./demo or the private real-media root)")
    ap.add_argument("--chrome", default=None, help="Chrome executable (default: Playwright's chromium)")
    ap.add_argument("--wait-ms", type=int, default=4500, help="wait after each deep link (job load)")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright

    demo = Path(a.root).resolve()
    cfg = load_config(demo / "config" / "demo.yaml")
    start = start_checkpoint(cfg)
    tj = _tasks(demo)
    st = next(t for t in tj["tasks"] if t["type"] == "state" and t["replica"] == 1)
    lm = next(t for t in tj["tasks"] if t["type"] == "landmark" and t["replica"] == 1)
    sj, lj = st["jobs"][0]["id"], lm["jobs"][0]["id"]
    creds = load_credentials()
    if not (creds.get("CVAT_USER") and creds.get("CVAT_PASSWORD")):
        print("UI check needs CVAT_USER / CVAT_PASSWORD (token login is not possible in the UI)")
        return 1
    host = creds["CVAT_HOST"].rstrip("/")
    q = cfg.get("demo.qc01")
    field, fix = q["field"], q["true_range_before"][1] + 1
    man = load_manifest(demo / "manifests")
    cal = {str(v): k for k, v in cfg.get("demo.calibration").items()}
    lm_frames = []
    for r in man.frame_map:
        if r.get("image_name") and r["image_name"] in lm["frame_names"]:
            i = lm["frame_names"].index(r["image_name"])
            what = cal.get(r["image_name"]) or cal.get(str(r["source_frame"])) or f"anchor, video frame {r['source_frame']}"
            lm_frames.append((i, f"{what} ({r['image_name']})"))
    lm_frames.sort()
    cue = [tuple(x) for x in cfg.get("demo.cue")] if cfg.get("demo.cue") else DEFAULT_CUE

    run = demo / "runs" / f"{now_tag()}-ui-show"
    run.mkdir(parents=True, exist_ok=True)
    demo_reset(demo, start, apply=True, log=print)
    rows, field_checks = [], {}
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=a.chrome, headless=True) if a.chrome else p.chromium.launch(headless=True)
            pg = b.new_context(viewport={"width": 1600, "height": 1000}).new_page()
            login(pg, host, creds)
            plan = [("landmark", i, w, f"{host}/tasks/{lm['task_id']}/jobs/{lj}?frame={i}") for i, w in lm_frames]
            plan += [("state", int(f), w, f"{host}/tasks/{st['task_id']}/jobs/{sj}?frame={f}") for f, w in cue]
            for n, (kind, f, what, url) in enumerate(plan):
                res = open_frame(pg, url, a.wait_ms)
                shot = run / f"{n:02d}_{kind}_f{f:05d}.png"
                if kind == "state" and f == fix:
                    field_checks[start] = read_field(pg, field)
                pg.screenshot(path=str(shot))
                ok = res["shown"] == str(f)
                rows.append({"kind": kind, "frame": f, "what": what, "url": url, "checkpoint": start, **res,
                             "frame_ok": ok, "screenshot": shot.name})
                print(f"{'OK ' if ok else 'BAD'} {kind:8s} frame {f:4d} shown={res['shown']:>4s} objects={res['objects']:2d}  {what[:70]}")
            demo_reset(demo, "corrected", apply=True, log=lambda *_: None)
            url = f"{host}/tasks/{st['task_id']}/jobs/{sj}?frame={fix}"
            res = open_frame(pg, url, a.wait_ms)
            field_checks["corrected"] = read_field(pg, field)
            shot = run / f"{len(rows):02d}_state_f{fix:05d}_corrected.png"
            pg.screenshot(path=str(shot))
            rows.append({"kind": "state", "frame": fix, "what": f"after fix: {field}=true from here", "url": url,
                         "checkpoint": "corrected", **res, "frame_ok": res["shown"] == str(fix), "screenshot": shot.name})
            b.close()
    finally:
        demo_reset(demo, start, apply=True, log=lambda *_: None)
    frames_ok = all(r["frame_ok"] for r in rows)
    state_has_track = all(r["objects"] > 0 for r in rows if r["kind"] == "state")
    empty_landmark = [r["frame"] for r in rows if r["kind"] == "landmark" and r["objects"] == 0]
    want_start = {"prepared": "false", "review_ready": "false", "corrected": "true"}.get(start)  # blank: no track to read
    qc_ok = (want_start is None or field_checks.get(start, "").lower() == want_start) \
        and field_checks.get("corrected", "").lower() == "true"
    ok = frames_ok and state_has_track and qc_ok
    result = {"pass": ok, "class_start_checkpoint": start, "frames_ok": frames_ok, "state_has_track": state_has_track,
              "landmark_frames_without_annotation": empty_landmark, "qc01_field": field, "qc01_fix_frame": fix,
              "qc01_value_by_checkpoint": field_checks, "rows": rows,
              "method": "real CVAT web UI driven by Playwright (headless Chromium); read-only, nothing saved from the browser"}
    (run / "show.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    cards = "\n".join(
        f'<figure><figcaption><b>{html.escape(r["kind"])} frame {r["frame"]}</b> [{r["checkpoint"]}] — {html.escape(r["what"])}'
        f' · <a href="{html.escape(r["url"])}">open in CVAT</a></figcaption><img src="{r["screenshot"]}" loading="lazy"></figure>' for r in rows)
    (run / "index.html").write_text(
        "<!DOCTYPE html><meta charset='utf-8'><title>Day 21 demo show deck</title><style>body{font:14px sans-serif;margin:20px}"
        "figure{margin:0 0 28px}img{max-width:100%;border:1px solid #ccc}</style>"
        f"<h1>Day 21 demo show deck</h1><p>Screenshots from the real CVAT UI ({html.escape(str(demo.name))}); "
        f"class start checkpoint <b>{start}</b>. Use as offline fallback if CVAT is down. Private if the root is private.</p>{cards}",
        encoding="utf-8")
    print(f"QC-01 {field} at frame {fix}: {field_checks}")
    if empty_landmark:
        print(f"landmark frames with no annotation (show as 'pre-label missed / label it yourself'): {empty_landmark}")
    print(f"UI show check: {'PASS' if ok else 'FAIL'} — deck {run / 'index.html'}")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
