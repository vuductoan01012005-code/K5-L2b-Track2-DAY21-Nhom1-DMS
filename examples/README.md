# Examples

Real outputs (not hand-written) of `python -m dms_lab demo rehearse --mode offline` on the synthetic demo clip:

| File | From |
|---|---|
| `issues_before.csv`, `issues_after.csv` | `check` on checkpoint `review_ready` (QC-01 seeded) and `corrected` |
| `summary_after.json` | `check` summary (units checked per layer, flags by rule/severity, `accuracy: not_evaluated`) |
| `events_before.csv`, `states_head.csv` | `normalize` output |
| `comparison.md`, `qc_form.csv`, `qc_summary.json` | `demo compare` with `demo/expected/adjudication.yaml` |
| `report_before.html`, `report_after.html` | `check` report (open in a browser): how-to-read guide, flags, and an explanation of each rule. Its job/frame links point to the offline fixture's fake task IDs, so they open nothing |

Commands:

```bash
python -m dms_lab normalize --input demo/offline/exports/before --out work/demo_before
python -m dms_lab check --input work/demo_before --out reports/demo_before
python -m dms_lab normalize --input fixtures/public/corrupt --manifest fixtures/public/manifest --out work/fx
python -m dms_lab check --input work/fx --out reports/fx --rule EVENT_DURATION,EVENT_STATE_CONFLICT
```
