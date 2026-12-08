"""CLI: python -m dms_lab <command> ...  (contract of slide 63 + demo commands)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import DEFAULT_CONFIG, REPO_ROOT, ConfigError, load_config


def _find_demo_root(p: Path) -> Path | None:
    p = Path(p).resolve()
    for cand in [p, *p.parents]:
        if (cand / "DEMO_ROOT").exists() and (cand / "config" / "demo.yaml").exists():
            return cand
    return None


def _cfg_for(args, path_hint: Path | None = None):
    """--config wins; otherwise a path inside a demo root auto-selects that demo's config (never the student's)."""
    if getattr(args, "config", None):
        return load_config(args.config)
    if path_hint is not None:
        root = _find_demo_root(path_hint)
        if root:
            print(f"(auto) demo root detected: using {root / 'config' / 'demo.yaml'}", file=sys.stderr)
            return load_config(root / "config" / "demo.yaml")
    return load_config(DEFAULT_CONFIG)


def cmd_preflight(a) -> int:
    from .preflight import print_results, run_preflight
    cfg = _cfg_for(a)
    return print_results(run_preflight(cfg, cvat=a.cvat, manifest_dir=a.manifest))


def cmd_labels(a) -> int:
    from .cvat_labels import write_label_files
    for p in write_label_files(_cfg_for(a)):
        print(f"wrote {p}")
    return 0


def cmd_prepare(a) -> int:
    from .prepare import prepare
    cfg = _cfg_for(a, Path(a.manifest))
    s = prepare(Path(a.manifest), Path(a.out), cfg, seed=a.seed, anchors_per_clip=a.anchors)
    print(json.dumps({k: v for k, v in s.items() if k != "clips"}, indent=2))
    for cid, c in s["clips"].items():
        print(f"{cid}: {c['frames']} frames cfr={c['cfr']} sha256={c['mp4_sha256'][:12]} anchors={len(c['anchors'])}")
    return 1 if s["manifest_errors"] else 0


def cmd_create_tasks(a) -> int:
    from .tasks import apply_tasks, plan_member_tasks, plan_tasks, record_ids
    cfg = load_config(a.config, overrides={"cvat": {"prefix": a.prefix}}) if a.prefix else _cfg_for(a)
    md = Path(a.manifest) if a.manifest else cfg.resolve(cfg.get("paths.manifests"))
    pr = Path(a.prepared) if a.prepared else cfg.resolve(cfg.get("paths.prepared"))
    if a.clips:
        try:
            plan = plan_member_tasks(cfg, md, pr, a.clips, replica=a.replica)
        except ValueError as e:
            print(f"create-tasks: {e}")
            return 1
    else:
        if a.replica != 1:
            print("create-tasks: --replica needs --clips")
            return 1
        plan = plan_tasks(cfg, md, pr)
    print(f"[{'APPLY' if a.apply else 'DRY-RUN'}] prefix={plan['prefix']} projects={plan['projects']}")
    for t in plan["tasks"]:
        print(f"  {t['name']}: {t['type']} replica={t['replica']} files={len(t['files'])}")
    if plan.get("unassigned_images"):
        print(f"  NOTE {len(plan['unassigned_images'])} image(s) belong to no video clip and are not in these tasks, e.g. {plan['unassigned_images'][0]}")
    if plan["missing_files"]:
        print(f"  MISSING {len(plan['missing_files'])} prepared files, e.g. {plan['missing_files'][0]}")
    if not a.apply:
        print("dry-run: nothing created. Re-run with --apply.")
        return 0 if not plan["missing_files"] else 1
    res = apply_tasks(cfg, plan, md)
    record_ids(res, md, cfg, group_id=a.group or plan["prefix"].replace("day21-", ""))
    print(f"recorded IDs in {md / 'tasks.json'}, frame_map.csv, assignments.csv")
    return 0


def cmd_export(a) -> int:
    from .tasks import export_all
    cfg = _cfg_for(a)
    md = Path(a.manifest) if a.manifest else cfg.resolve(cfg.get("paths.manifests"))
    export_all(md, Path(a.out), cfg, replica=a.replica)
    return 0


def cmd_normalize(a) -> int:
    from .normalize import NormalizeError, run_normalize
    cfg = _cfg_for(a, Path(a.input))
    try:
        res = run_normalize(Path(a.input), Path(a.out), cfg, manifest_dir=Path(a.manifest) if a.manifest else None)
    except (NormalizeError, ConfigError) as e:
        print(f"normalize: ERROR {e}", file=sys.stderr)
        return 1
    except Exception as e:  # manifest errors etc.
        print(f"normalize: ERROR {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    c = res.report["counts"]
    print(f"normalize: states={c['states']} events={c['events']} unknown={c['unknown']} landmarks={c['landmarks']} faces={c['faces']}"
          f" issues={len(res.issues)} -> {a.out}")
    ne = res.report.get("not_exported", {})
    if ne.get("clips") or ne.get("images"):
        print(f"  NOTE not in these exports: clips {ne.get('clips', [])}, {len(ne.get('images', []))} landmark image(s)"
              " (expected for one member's own exports; the merged group folder must have none)")
    for i in res.issues:
        if i.severity == "blocker":
            print(f"  BLOCKER {i.rule_id}: {i.observed} (expected {i.expected})", file=sys.stderr)
    return 2 if res.blocked else 0


def cmd_check(a) -> int:
    from .base_checks import RULES, run_checks
    from .cli_helpers import write_check_outputs
    cfg = _cfg_for(a, Path(a.input))
    rules = set(a.rule.split(",")) if a.rule else None
    if rules and not rules <= set(RULES):
        print(f"check: unknown rule(s) {sorted(rules - set(RULES))}", file=sys.stderr)
        return 1
    try:
        issues, ctx = run_checks(Path(a.input), cfg, rules)
    except Exception as e:
        print(f"check: ERROR {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    fmts = tuple(a.format.split(",")) if a.format else ("csv", "json", "html")
    s = write_check_outputs(issues, ctx, Path(a.out), cfg, fmts, rules)
    sev = s["by_severity"]
    print(f"check: {s['flags_total']} flags (blocker {sev['blocker']}, error {sev['error']}, review {sev['review']}) -> {a.out}")
    for r, n in s["by_rule"].items():
        print(f"  {r}: {n}")
    return 2 if sev["blocker"] else 0


def cmd_compare(a) -> int:
    """Agreement / before-after metrics between two normalized folders (reference vs prediction)."""
    import csv
    from .metrics import landmark_agreement, match_events, state_agreement
    from .report import write_json
    cfg = _cfg_for(a, Path(a.ref))

    def rd(d, n):
        p = Path(d) / n
        return list(csv.DictReader(p.open(newline="", encoding="utf-8"))) if p.exists() else []
    fields = ["eye_left", "eye_right", "eye", "mouth", "head", "gaze", "yawn_event", "eyes_closed_event", "phone_event"]
    ref_st, pred_st = rd(a.ref, "states.csv"), rd(a.pred, "states.csv")
    ref_ev, pred_ev = rd(a.ref, "events.csv"), rd(a.pred, "events.csv")
    ref_lm, pred_lm = rd(a.ref, "landmarks.csv"), rd(a.pred, "landmarks.csv")
    if a.intersect:   # overlap subset: compare only clips / anchor frames present in BOTH folders
        clips = {r["clip_id"] for r in pred_st} & {r["clip_id"] for r in ref_st}
        ref_st, pred_st = [r for r in ref_st if r["clip_id"] in clips], [r for r in pred_st if r["clip_id"] in clips]
        ref_ev, pred_ev = [r for r in ref_ev if r["clip_id"] in clips], [r for r in pred_ev if r["clip_id"] in clips]
        frames = {(r["clip_id"], r["source_frame"]) for r in pred_lm} & {(r["clip_id"], r["source_frame"]) for r in ref_lm}
        ref_lm = [r for r in ref_lm if (r["clip_id"], r["source_frame"]) in frames]
        pred_lm = [r for r in pred_lm if (r["clip_id"], r["source_frame"]) in frames]
    res = {"reference": a.ref, "prediction": a.pred, "intersect": bool(a.intersect),
           "note": "If the reference is another annotator (not adjudicated gold) this is AGREEMENT, not accuracy.",
           "states": state_agreement(ref_st, pred_st, fields),
           "events": match_events(ref_ev, pred_ev, tiou_thr=cfg.get("event_matching.tiou_threshold", 0.5),
                                  tol_frames=cfg.get("event_matching.boundary_tolerance_frames", 3)),
           "landmarks": landmark_agreement(ref_lm, pred_lm, rd(a.ref, "faces.csv"),
                                           tol_vis=cfg.get("landmark.tolerance_visible_px", 5), tol_occ=cfg.get("landmark.tolerance_occluded_px", 20))}
    write_json(Path(a.out), res)
    ev, lm, st = res["events"], res["landmarks"], res["states"]
    print(f"compare -> {a.out}\n  events: TP={ev['tp']} FP={ev['fp']} FN={ev['fn']} F1={ev['f1']}\n"
          f"  landmarks: expected={lm['points_expected']} errors={lm['point_errors']} NME={lm['nme']}\n"
          f"  states: frames={st['frames']} frame_error_rate={st['frame_error_rate']}")
    return 0


def cmd_qc(a) -> int:
    import yaml
    from .qc import Layer, QCInput, decide, write_qc_form_template
    if a.form_template:
        from .manifests import load_manifest
        from .normalize import file_sha
        md = Path(a.manifest)
        man = load_manifest(md)
        write_qc_form_template(Path(a.form_template), sorted(man.clips), file_sha(md / "clips.csv")[:12],
                               stills={c for c, r in man.clips.items() if r["source_uri"].startswith("stills:")})
        print(f"qc: wrote QC form template ({len(man.clips)} clips) -> {a.form_template}")
        if not a.input:
            return 0
    if not a.input:
        raise SystemExit("qc: --input is required (or use --form-template alone)")

    def run(path: str) -> dict:
        d = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        q = QCInput(layers=[Layer(**l) for l in d["layers"]], **{k: v for k, v in d.items() if k != "layers"})
        return decide(q)

    r = {"before": run(a.before), "after": run(a.input)} if a.before else run(a.input)
    print(json.dumps(r, indent=2))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(r, indent=2) + "\n", encoding="utf-8")
    return 0


def cmd_demo(a) -> int:
    from . import demo
    root = Path(a.root).resolve()
    cfgp = Path(a.config) if getattr(a, "config", None) else None
    try:
        if a.demo_cmd == "acquire":
            from .acquire import acquire
            r = acquire(root, a.source, apply=a.apply, from_local=Path(a.from_local) if a.from_local else None,
                        list_only=a.list_members, selection=Path(a.selection) if a.selection else None,
                        max_download_mib=a.max_download_mib)
            print(f"acquire {a.source}: {r['status']}" + (f" — {r['blocker']}" if r.get("blocker") else ""))
            return 0 if r["status"] == "OK" else 3
        if a.demo_cmd == "inspect-media":
            from .real_media import inspect_media
            inspect_media(root)
            return 0
        if a.demo_cmd == "verify-real":
            from .real_validation import verify_real
            r = verify_real(root, apply=a.apply, cfg_path=cfgp)
            return 0 if r["status"] in ("LIVE_READY", "DRY_RUN_OK") else 2
        if a.demo_cmd == "prepare":
            demo.demo_prepare(root, cfgp)
            return 0
        if a.demo_cmd == "preflight":
            return demo.demo_preflight(root, a.mode, cfgp)
        if a.demo_cmd == "provision":
            demo.demo_provision(root, a.apply, cfgp, checkpoint=a.checkpoint)
            return 0
        if a.demo_cmd == "reset":
            demo.demo_reset(root, a.checkpoint, a.apply, cfgp)
            if not a.apply:
                print("dry-run: nothing changed. Re-run with --apply (a backup is written first).")
            return 0
        if a.demo_cmd == "rehearse":
            r = demo.demo_rehearse(root, a.mode, cfgp)
            return 0 if all(g.get("pass") in (True, "manual") for g in r["gates"].values()) else 2
        if a.demo_cmd == "compare":
            demo.demo_compare(root, Path(a.run) if a.run else None, cfgp)
            return 0
    except demo.DemoError as e:
        print(f"demo {a.demo_cmd}: ERROR {e}", file=sys.stderr)
        return 1
    return 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m dms_lab", description="Day 21 DMS annotation & QC lab toolkit")
    sub = p.add_subparsers(dest="cmd", required=True)

    def cfg_arg(sp):
        sp.add_argument("--config", help="lab config YAML (default config/lab.yaml; a demo path auto-selects demo config)")

    sp = sub.add_parser("preflight", help="read-only environment/schema/manifest/CVAT checks (exit 0 = pass)")
    cfg_arg(sp)
    sp.add_argument("--manifest", help="manifest dir (default paths.manifests)")
    sp.add_argument("--cvat", choices=["auto", "on", "off"], default="auto", help="check CVAT connectivity (auto: warn only)")
    sp.set_defaults(fn=cmd_preflight)

    sp = sub.add_parser("labels", help="regenerate config/cvat_*_labels.json from the YAML schema")
    cfg_arg(sp)
    sp.set_defaults(fn=cmd_labels)

    sp = sub.add_parser("prepare", help="verify/render clips, extract anchors, write frame_map (idempotent, offline)")
    cfg_arg(sp)
    sp.add_argument("--manifest", required=True, help="path to clips.csv")
    sp.add_argument("--out", required=True, help="prepared output dir")
    sp.add_argument("--seed", type=int, default=21)
    sp.add_argument("--anchors", type=int, default=12, help="anchors per clip when the manifest has none")
    sp.set_defaults(fn=cmd_prepare)

    sp = sub.add_parser("create-tasks", help="create CVAT projects/tasks for the prefix (dry-run default)")
    cfg_arg(sp)
    sp.add_argument("--manifest")
    sp.add_argument("--prepared")
    sp.add_argument("--group", help="group id written to assignments.csv")
    sp.add_argument("--prefix", help="override cvat.prefix (day21-gXX)")
    sp.add_argument("--clips", help="per-member tasks on your own CVAT: 'all' or comma list (e.g. c1); each clip -> state task + "
                                    "landmark task with that clip's images")
    sp.add_argument("--replica", type=int, default=1, choices=[1, 2], help="2 = independent overlap copy (only the overlap clip)")
    g = sp.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", default=True)
    g.add_argument("--apply", action="store_true")
    sp.set_defaults(fn=cmd_create_tasks)

    sp = sub.add_parser("export", help="annotations-only export of every task in tasks.json (read-only)")
    cfg_arg(sp)
    sp.add_argument("--manifest")
    sp.add_argument("--out", required=True)
    sp.add_argument("--replica", type=int, default=1)
    sp.set_defaults(fn=cmd_export)

    sp = sub.add_parser("normalize", help="CVAT XML/zip exports -> states/landmarks/events/unknown CSV")
    cfg_arg(sp)
    sp.add_argument("--input", required=True, help="export file or directory (xml/zip)")
    sp.add_argument("--out", required=True)
    sp.add_argument("--manifest", help="manifest dir (default paths.manifests of the config)")
    sp.set_defaults(fn=cmd_normalize)

    sp = sub.add_parser("check", help="baseline QC rules -> issues.csv, summary.json, report.html (exit 2 on blocker)")
    cfg_arg(sp)
    sp.add_argument("--input", required=True, help="normalized folder")
    sp.add_argument("--out", required=True)
    sp.add_argument("--rule", help="comma list of rule IDs to keep")
    sp.add_argument("--format", help="comma list of csv,json,html (json always written)")
    sp.set_defaults(fn=cmd_check)

    sp = sub.add_parser("compare", help="metrics between two normalized folders (agreement or vs reference)")
    cfg_arg(sp)
    sp.add_argument("--ref", required=True)
    sp.add_argument("--pred", required=True)
    sp.add_argument("--out", required=True, help="output JSON")
    sp.add_argument("--intersect", action="store_true", help="overlap subset: only clips/anchors present in both folders")
    sp.set_defaults(fn=cmd_compare)

    sp = sub.add_parser("qc", help="Release/Hold/Rework decision from a QC YAML (per-layer counts); QC form template")
    sp.add_argument("--input", help="QC YAML of the checked sample (after review/fix)")
    sp.add_argument("--before", help="QC YAML of the first pass: output becomes {before, after}")
    sp.add_argument("--out", help="also write the decision JSON here (e.g. qc/qc_summary.json)")
    sp.add_argument("--form-template", help="write the QC form CSV (items A1-A8, B1-B7 per clip) here, e.g. qc/qc_form.csv")
    sp.add_argument("--manifest", default="data/manifests", help="manifest dir for --form-template")
    sp.set_defaults(fn=cmd_qc)

    sp = sub.add_parser("demo", help="instructor demo workflow")
    dsub = sp.add_subparsers(dest="demo_cmd", required=True)
    for name, hlp in (("prepare", "render demo clip, anchors, snapshots, offline fixtures, expected flags"),
                      ("preflight", "check demo package (live: also CVAT + provisioned tasks)"),
                      ("provision", "create/reuse day21-demo tasks (dry-run default)"),
                      ("reset", "restore a checkpoint into demo tasks (dry-run default, backup first)"),
                      ("rehearse", "offline: fixtures before/after; live: CVAT round-trip + QC-01 + reset gates"),
                      ("compare", "before/after comparison + QC form/summary for a run"),
                      ("acquire", "real media: inventory / download / import approved sources (dry-run default)"),
                      ("inspect-media", "ffprobe + decode check + previews of acquired media; writes media_inventory.json"),
                      ("verify-real", "real-data gates R01-R09 on the private demo root (dry-run default)")):
        d = dsub.add_parser(name, help=hlp)
        d.add_argument("--root", default=str(REPO_ROOT / "demo"), help="demo root (default ./demo)")
        d.add_argument("--config", help="demo config (default <root>/config/demo.yaml)")
        if name in ("preflight", "rehearse"):
            d.add_argument("--mode", choices=["live", "offline"], default="offline")
        if name == "acquire":
            d.add_argument("--source", required=True, help="source id from config/demo_sources.catalog.yaml")
            d.add_argument("--from-local", help="import files already downloaded in a browser / provided by the class")
            d.add_argument("--list-members", action="store_true", help="read zip index over HTTP Range only (no media)")
            d.add_argument("--selection", help="selection.yaml with downloads: [...]")
            d.add_argument("--max-download-mib", type=int, default=1024)
        if name in ("provision", "reset", "acquire", "verify-real"):
            g = d.add_mutually_exclusive_group()
            g.add_argument("--dry-run", action="store_true", default=True)
            g.add_argument("--apply", action="store_true")
            if name in ("provision", "reset"):
                d.add_argument("--checkpoint", choices=["blank", "prepared", "review_ready", "corrected"], default=None,
                               help="default: demo.class_start_checkpoint in the demo config (review_ready)")
        if name == "compare":
            d.add_argument("--run", help="run folder (default: latest demo/runs/<tag>)")
    sp.set_defaults(fn=cmd_demo)
    return p


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
