"""Optional D04/D06 UI smoke test: perform the QC-01 fix through the real CVAT web UI (headless Chrome).

Requires: `pip install playwright` (separate venv is fine) and Google Chrome or `playwright install chromium`.
Flow: reset demo to review_ready -> log in -> open the state job at frame 165 (deep link) -> set
eyes_closed_event=true on that keyframe -> click Save -> export annotations-only -> normalize -> check ->
compare with demo/expected/expected_flags.json["after"] -> reset demo to the class start checkpoint.

python scripts/ui_smoke_qc01.py [--root ../instructor_private/demo] [--chrome "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"] [--keep]
Covers: deep link, attribute edit on a keyframe, Save, export. Drawing skeletons, groups and visibility toggles are
not part of the show-style demo: students explore them (STUDENT_LAB.md §5.1).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dms_lab.cvat_api import CvatClient, load_credentials  # noqa: E402
from dms_lab.demo import _tasks, demo_reset, norm_check, now_tag  # noqa: E402
from dms_lab.config import load_config  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default=None, help="Chrome executable (default: Playwright's chromium)")
    ap.add_argument("--keep", action="store_true", help="do not reset to the class start checkpoint at the end")
    ap.add_argument("--root", default=str(ROOT / "demo"), help="demo root (synthetic ./demo or the private real-media root)")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    demo = Path(a.root).resolve()
    cfg = load_config(demo / "config" / "demo.yaml")
    tj = _tasks(demo)
    st = next(t for t in tj["tasks"] if t["type"] == "state" and t["replica"] == 1)
    lm = next(t for t in tj["tasks"] if t["type"] == "landmark" and t["replica"] == 1)
    job = st["jobs"][0]["id"]
    creds = load_credentials()
    if not (creds.get("CVAT_USER") and creds.get("CVAT_PASSWORD")):
        print("UI test needs CVAT_USER / CVAT_PASSWORD (token login is not possible in the UI)")
        return 1
    host = creds["CVAT_HOST"].rstrip("/")
    demo_reset(demo, "review_ready", apply=True, log=print)
    q = cfg.get("demo.qc01")
    field = q["field"]
    event = next(k for k, d in cfg.taxonomy["events"].items() if d["attribute"] == field)
    fix_frame = q["true_range_before"][1] + 1
    run = demo / "runs" / f"{now_tag()}-ui-smoke"
    run.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=a.chrome, headless=True) if a.chrome else p.chromium.launch(headless=True)
        pg = b.new_context(viewport={"width": 1600, "height": 1400}).new_page()
        pg.goto(f"{host}/auth/login")
        pg.fill("#credential", creds["CVAT_USER"])
        pg.wait_for_timeout(400)
        if pg.locator("#password").count() == 0:
            pg.keyboard.press("Enter")
            pg.wait_for_timeout(800)
        pg.fill("#password", creds["CVAT_PASSWORD"])
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(3000)
        pg.goto(f"{host}/tasks/{st['task_id']}/jobs/{job}?frame={fix_frame}")
        pg.wait_for_timeout(6000)
        shown = pg.locator(".cvat-player-frame-selector input, input.ant-input-number-input").first.input_value()
        pg.get_by_text("DETAILS").click()
        pg.wait_for_timeout(800)
        w = pg.locator(".cvat-object-item-attribute-wrapper").filter(has_text=field)
        before = w.inner_text().replace("\n", " ")
        w.locator(".ant-select").click()
        pg.wait_for_timeout(400)
        pg.locator(".ant-select-dropdown:visible .ant-select-item-option", has_text="true").first.click()
        pg.wait_for_timeout(600)
        after_ui = w.inner_text().replace("\n", " ")
        pg.locator(".cvat-annotation-header-save-button").click()
        pg.wait_for_timeout(3000)
        pg.screenshot(path=str(run / "ui_after_save.png"))
        b.close()
    print(f"UI: frame selector shows {shown}; attribute before='{before}' -> set true; saved")
    c = CvatClient()
    c.export_annotations("tasks", st["task_id"], cfg.get("cvat.video_export_format"), run / "exports" / "after" / f"{st['name']}.zip")
    c.export_annotations("tasks", lm["task_id"], cfg.get("cvat.image_export_format"), run / "exports" / "after" / f"{lm['name']}.zip")
    issues, _ = norm_check(run / "exports" / "after", run / "work" / "after", run / "reports" / "after", cfg, demo / "manifests")
    exp = json.loads((demo / "expected" / "expected_flags.json").read_text())["after"]
    ok = {i.issue_id for i in issues} == set(exp) and str(shown) == str(fix_frame)
    ev = [r for r in csv.DictReader((run / "work" / "after" / "events.csv").open()) if r["event"] == event]
    print(f"{event} events after UI fix:", [(r["start"], r["end"], r["status"]) for r in ev])
    result = {"pass": ok, "task_id": st["task_id"], "job_id": job, "frame": fix_frame, "frame_shown": str(shown), "field": field,
              "attribute_before": before, "attribute_after": after_ui, "issues_after": sorted(i.issue_id for i in issues),
              "expected_after": sorted(exp), "events_after": [(r["start"], r["end"], r["status"]) for r in ev],
              "screenshot": str(run / "ui_after_save.png"), "method": "real CVAT web UI driven by Playwright (headless Chromium)"}
    (run / "ui_fix.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"UI smoke QC-01: {'PASS' if ok else 'FAIL'} — report {run / 'reports' / 'after' / 'report.html'}")
    if not a.keep:
        demo_reset(demo, None, apply=True, log=print)  # class start checkpoint
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
