# AGENTS.md — rules for coding agents working in this repo

1. **Never write to a CVAT server without an explicit `--apply` from the user.** All write commands default to dry-run and
   only touch projects/tasks named `day21-demo*` or `day21-gXX*`. Never delete projects/tasks; never touch other prefixes.
2. **Real face data only through `demo acquire`, only outside this repo.** The committed demo (`demo/`) is synthetic; its media is
   rendered by the coach repo (`python -m coach.demo_build`). **Never add a renderer, a timeline/recipe or any code that
   generates media or truth to this repo**: knowing the renderer lets students recover the answers from the pixels. Real media (plan v1.2 §3.4) is fetched/imported only by `python -m dms_lab demo acquire` for
   sources listed in `config/demo_sources.catalog.yaml` AND approved in the private
   `<root>/acquisition/sources.approved.yaml` (permission_ref, approved_by, allowed_actions, byte_budget), into a root
   outside every git work tree (default `../instructor_private/demo`; the code refuses roots inside git). Never fill
   access forms or log in on the user's behalf; never commit media, gold, previews or task IDs; never send images,
   frames or landmark coordinates to external services (MediaPipe pre-labelling runs locally).
3. **Credentials** come from env/.env (`CVAT_HOST`, `CVAT_TOKEN` or `CVAT_USER`/`CVAT_PASSWORD`). Never print, log or commit them.
4. **Schema is fixed by the course:** 50 point IDs and the 7 skeleton names (Bài 3). Lab v1.1 additions live in
   `config/taxonomy.v1.1.yaml`; regenerate CVAT label JSON with `python -m dms_lab labels`, never hand-edit IDs.
5. **Raw exports are read-only.** `normalize`/`check` must never modify inputs; outputs go to new folders.
6. **Fail closed.** If a frame/task mapping is unknown, emit a blocker (`BAD_FRAME_MAP`, `EXPORT_COVERAGE`) instead of guessing.
7. **Do not claim live results from offline fixtures.** `demo rehearse --mode offline` proves the pipeline only.
8. **Student repo boundary:** no group gold, no hidden tests, no bonus algorithms here (they belong to the coach repo).
9. Real-media demo: `demo verify-real --root ../instructor_private/demo --apply` writes the R01–R09 report. Do not mark
   `LIVE_READY` while R05 (reviewer sign-off in `reference/review.yaml`) or R09 (show rehearsal signed in `review.yaml`) are pending.
   The demo is show-style: never add live-annotation steps for the instructor; hands-on work belongs in `STUDENT_LAB.md` §5.1.
10. Before finishing: `python -m pytest -q`, `python -m dms_lab demo rehearse --mode offline`, and — if a server is
   available and the user agreed — `python -m dms_lab demo rehearse --mode live`. Record results in TEST_RESULTS.md.

Deterministic verify snippet:

```bash
python -m dms_lab preflight --cvat off && python -m pytest -q && python -m dms_lab demo rehearse --mode offline
```
