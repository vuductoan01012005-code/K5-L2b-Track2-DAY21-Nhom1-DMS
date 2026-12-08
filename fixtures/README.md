# Fixtures

Everything here is **synthetic**: geometric coordinates and per-frame states written as CVAT-1.1-style XML by
`dms_lab.cvat_xml` (marked `<synthetic_fixture>true</synthetic_fixture>`). There are no images and no faces.
Rebuilt by the course team (coach repo: `python -m coach.build_fixtures`).

`public/` (for students):

| Folder | Content |
|---|---|
| `manifest/` | `clips.csv` + `frame_map.csv` for clip `fx01` (120 frames, CFR 30) and 2 anchor images |
| `clean/` | state track + landmark XML that pass every baseline rule (includes a blink, an outside gap, a mask) |
| `corrupt/` | same data with seeded defects C1–C7 |
| `expected.json` | flags the baseline checker must produce on each folder |

Seeded defects in `corrupt/` and how a reviewer should read them:

| ID | Defect | Flag | error or review? |
|---|---|---|---|
| C1 | eyes_closed_event true for only 15 frames (30–44) while both eyes stay closed 30–49 | `EVENT_DURATION` 30–44 + `EVENT_STATE_CONFLICT` 45–49 | error: rule violated (fix the event boundary from the evidence) |
| C2 | `eye=closed` while left closed / right open | `EYE_AGGREGATE_MISMATCH` | error: aggregate must be `unknown` + `asymmetric` |
| C3 | gaze unknown inside a masked segment with `review_reason=occlusion` | none | valid: unknown with a reason |
| C4 | gaze unknown with `review_reason=none` | `UNKNOWN_NO_REASON` | review: maybe the annotator forgot the reason |
| C5 | visible point 20 has NaN coordinates | `INVALID_COORD` | error |
| C6 | point 27 missing | `MISSING_POINT_ID` | error (use `outside` + reason instead of deleting) |
| C7 | inner lip all outside but `visibility_reason=none` | `OUTSIDE_REASON` + `VISIBILITY_MIN` | review: add the reason (mask) |

Try it:

```bash
python -m dms_lab normalize --input fixtures/public/corrupt --manifest fixtures/public/manifest --out work/fx_corrupt
python -m dms_lab check --input work/fx_corrupt --out reports/fx_corrupt
```

A flag is a request to look, not proof of a wrong label. The instructor keeps hidden, randomized fixtures
(including the bonus cases T06–T08, T18–T19, T22–T23) outside this repo.
