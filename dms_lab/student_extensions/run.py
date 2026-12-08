"""Run a student extension on a normalized folder: python -m dms_lab.student_extensions.run --module pkg.mod --input work/ --out reports/x"""
from __future__ import annotations

import argparse
import csv
import importlib
import sys
from pathlib import Path

from ..cli_helpers import write_check_outputs
from ..base_checks import Ctx
from ..config import load_config
from .protocol import Extension, ExtensionContext


def _read(p: Path):
    return list(csv.DictReader(p.open(newline="", encoding="utf-8"))) if p.exists() else []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--module", required=True, help="module exposing EXTENSION (an Extension instance)")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config")
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    mod = importlib.import_module(a.module)
    ext = getattr(mod, "EXTENSION", None)
    if not isinstance(ext, Extension):
        print("module must define EXTENSION implementing student_extensions.Extension", file=sys.stderr)
        return 1
    w = Path(a.input)
    ctx = ExtensionContext(w, cfg, _read(w / "states.csv"), _read(w / "landmarks.csv"), _read(w / "faces.csv"), _read(w / "events.csv"))
    issues = ext.run(ctx)
    bad = [i for i in issues if not i.rule_id.startswith("X_") or i.rule_id not in ext.rule_ids]
    if bad:
        print(f"extension emitted undeclared rule ids: {sorted({i.rule_id for i in bad})}", file=sys.stderr)
        return 1
    s = write_check_outputs(issues, Ctx(w, cfg), Path(a.out), cfg, rules=set(ext.rule_ids))
    print(f"{ext.name}: {s['flags_total']} flags -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
