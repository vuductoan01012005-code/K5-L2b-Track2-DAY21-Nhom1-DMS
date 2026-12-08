# Test results (run for real, 2026-11-30)

Machine: macOS 26 (Darwin 25.5, Apple Silicon). CVAT Community 2.75.1 (Docker, localhost:8080). No GPU.

## Kiểm lại sau khi sửa xác thực và rubric ngày 06/12/2026

| Phần kiểm | Kết quả |
|---|---|
| Setup trên bản clone sạch | Windows PowerShell, Python 3.11.9, CVAT Community v2.75.0. Chuẩn bị gói g03 rồi chạy preflight bằng PAT lưu trong `.env`, đạt 29 kiểm tra, 0 FAIL, 0 WARN. Token cũ và tài khoản CVAT local cũng xác thực thành công. |
| Bài nộp từ CVAT local | Tạo 8 task, nhập nhãn mô phỏng qua API, xuất 6 ZIP before, 6 ZIP after và 2 ZIP overlap. Chạy `normalize`, `check`, `compare --intersect` và `qc`. Gom bài theo hướng dẫn PowerShell, cấu hình Git trong bản clone và push vào Git local. Coach clone đúng tag `day21-submission` và chấm 96/96 điểm tự động, 0 cờ. |
| Kiểm rubric và bài lỗi | Bảng đóng góp tiếng Việt đạt 2/2. Lặp tên vai nhận 0/2 điểm đóng góp, ghi từ `guideline` mà thiếu số phiên bản nhận 0/2 điểm phiên bản. Bài thiếu `qc_summary.json` nhận 94/96 và `review`. ZIP hỏng nhận `error` và để trống điểm. |
| Test tự động | Student đạt 84 test, bỏ qua một test live. Coach đạt 31 test, bỏ qua một test symlink trên Windows. Diễn tập offline đạt. |

Lượt QA dùng nhãn mô phỏng và Git local. Thao tác gán tay và nộp trên LMS chưa được kiểm trong lượt này.

## CVAT local trên Windows ngày 06/12/2026

| Phần kiểm | Kết quả |
|---|---|
| CVAT Community v2.75.0 | Chạy Docker Compose trên localhost. Hai tài khoản QA thường đều đạt `preflight --cvat on` với 29 kiểm tra, 0 FAIL, 0 WARN. Mỗi gói tạo đủ 8 task. |
| Chạy lại tạo task | Khi chạy đồng thời, một lượt gặp HTTP 429, lượt còn lại timeout lúc kiểm frame. Thử lại tuần tự thì cả hai dùng đúng task ID cũ. |
| Xuất và kiểm nhãn | Đưa nhãn mô phỏng vào CVAT, xuất 6 ZIP lượt đầu, 6 ZIP sau sửa và 2 ZIP overlap cho mỗi bài. Làm sạch metadata tài khoản rồi chạy `normalize`, `check`, `compare --intersect` và `qc`. |
| Nộp và chấm | Gom bài bằng PowerShell, push vào repo Git local thử và clone lại đúng tag `day21-submission`. Cả hai bài đạt 96/96 điểm tự động, không có cờ. |
| Batch có bài lỗi | Bài hợp lệ 96/96. Bài thiếu báo cáo QC có `review`, 91/96. ZIP hỏng có `error` và không có điểm. Batch trả mã 1 và giữ các kết quả đã chấm. |

Nhãn dùng trong lượt kiểm là nhãn mô phỏng đưa vào CVAT qua API. Luồng tạo task, xử lý video và xuất nhãn chạy trên CVAT thật. Repo nhận bài là Git local.

## Kiểm lại trên Windows ngày 06/12/2026

| Phần kiểm | Kết quả |
|---|---|
| Setup PowerShell với Python 3.11.9 | Hai bản clone sạch cài thư viện từ `requirements.txt`, tạo `.env`, giải nén g03/g01 và chạy `prepare`. Mỗi gói đạt preflight offline với 0 FAIL, 0 WARN. Preflight `--cvat on` khi thiếu thông tin đăng nhập trả mã 1. |
| Test Student và tập dượt | `pytest` đạt 81 test, bỏ qua một test live. `demo rehearse --mode offline` đạt. |
| Bài nộp g03/g01 | Mỗi bài dùng 14 ZIP annotations-only mô phỏng. Chạy `normalize`, `check`, `compare`, `qc` và gom bài bằng lệnh PowerShell trong `SUBMISSION.md`. Coach clone lại tag `day21-submission` của mỗi repo mô phỏng local và chấm 96/96 điểm tự động, không có cờ. |
| Grader Coach | 28 test đạt, một test symlink bỏ qua do quyền trên Windows. Batch gồm bài hợp lệ (96/96), bài sai báo cáo QC (91/96, `review`) và ZIP hỏng (`error`). Batch trả mã 1 và giữ kết quả từng bài. |

Lượt này dùng export mô phỏng và repo nhận bài trên local. Giao diện CVAT thật và thao tác nộp trên LMS chưa được chạy.

## Unit / fixture tests

| Environment | Command | Result |
|---|---|---|
| Python 3.12.13 (conda env) | `python -m pytest -q` | **74 passed, 1 skipped** (skipped = live test; v1.2 added tests/test_acquire.py 18 + tests/test_real_media.py 6) |
| Python 3.13.5, fresh `git clone` + fresh venv from `requirements.txt` (numpy 2.5.5, opencv-python-headless 5.1.0.95, PyYAML 6.0.4, defusedxml 0.7.1, requests 2.34.2, pytest 9.2.0) | `python -m pytest -q` | **50 passed, 1 skipped** |
| Python 3.12, live CVAT | `DMS_LIVE=1 python -m pytest -q tests/test_demo_offline.py` | **4 passed** |

Covered plan cases: T01–T05, T09–T17, T20, T21, T24, T25 (offline writer + live round-trip via rehearse), T26, plus eye
aggregation table, gaze-down-not-phone, missed event, unknown-without-reason, partial status, XSS escaping, stable IDs,
extension interface, public fixture expectations. T06–T08, T18, T19, T22, T23 are bonus cases tested in the coach repo.

## Demo gates (instructor package)

| Gate | Command | Result |
|---|---|---|
| Preflight live | `python -m dms_lab demo preflight --mode live` | 35 checks, 0 FAIL, 0 WARN |
| D02 isolation (auto part) | `demo rehearse --mode live` | PASS — re-provision reused the same task IDs; only `day21-demo-*` |
| D03 round-trip | `demo rehearse --mode live` | PASS — CVAT 1.1 import → export → normalized states/events/landmarks/unknown identical |
| D05 temporal | `pytest tests/test_temporal.py` | PASS (T09–T15) |
| D06 QC live | `demo rehearse --mode live` | PASS — QC-01 `EVENT_DURATION` at 150–164 with job/frame URL; after fix: gone, no new flags |
| D06 via real UI | `scripts/ui_smoke_qc01.py` (headless Chrome, Playwright 1.65) | PASS — deep link `?frame=165`, attribute edit on keyframe, Save, export → events 150–240 confirmed, flags = expected |
| D07 reset | `demo rehearse --mode live` | PASS — dry-run unchanged, apply ×2 equivalent, foreign task refused |
| D08 offline | `demo rehearse --mode offline` | PASS (also in the fresh clone on Python 3.13) |
| D01 real media | — | BLOCKED (synthetic media only; see BLOCKERS.md B1) |
| D04 manual UI rows 1–5, D02 student accounts | — | MANUAL (BLOCKERS.md B3, B4) |

Live rehearse time: ~52–71 s. Determinism: `demo prepare` in the fresh clone (Python 3.13, OpenCV 5.1) reproduced
byte-identical snapshots and expected flags.

## Student workflow from a fresh clone (Python 3.13)

`preflight` (0 FAIL) → `prepare` on a coach group package (3 × 480 frames, CFR verified from per-frame PTS) →
`create-tasks --dry-run` → `--apply --prefix day21-g02` (6 tasks) → second `--apply` reused all tasks after media
verification → `export` → `normalize` → `check` (exit 2 with `MISSING_DRIVER` blockers on empty tasks, as designed).
Test projects were deleted afterwards.

## Real-media demo (plan v1.2, private root `../instructor_private/demo`, 2026-11-30)

No media, gold, task IDs or previews are committed; numbers below come from `reports/real_validation.json` there.

| Step / gate | Command | Result |
|---|---|---|
| Inventory over HTTP Range | `demo acquire --source driveact --list-members` | 4 archives indexed with ~13–33 KB each (no media bytes) |
| R01 acquisition | `demo acquire ... --apply` (twice) | Drive&Act activity labels (8.8 MB, whole GET) + 1 NIR video member (52.7 MB via Range from a 2.5 GB zip; 58.7 MB transferred); 2nd run = cache hits, 0 new requests; VinUni sample imported as approved_local (2759 files, 0 bytes downloaded); NITYMED/YawDD/DMD → `BLOCKED_ACCESS` (form/login); 18 mock tests (budget, Range ignored, HTML login page, unsafe zip members, expired approval, root in git) pass |
| R02 media / frame map | `demo inspect-media`, `demo prepare` | Source CFR 30 by per-frame PTS (27 319 frames), clip 480 frames (14720–15199, 16.0 s) CFR30, no resampling; pixel check of task→source mapping on 13 frames: mapped frame always the closest of k−1/k/k+1; 3 calibration stills byte-identical to source |
| R03 installed code | `verify-real --apply` | CLI help OK, FFmpeg 9.1, CVAT 2.75.1, full pytest 74 passed |
| R04 real tasks | `demo provision --apply` | `day21-demo-real-state-real-vid01` (480 frames) + `day21-demo-real-landmark-images` (11 images); media verified frame-by-frame; re-provision reused IDs |
| D02/D03/D06/D07 on real tasks | `demo rehearse --mode live` | PASS (77 s): QC-01 `EVENT_DURATION` at [216, 240] with job/frame URL; import→export identical |
| R05 gold & export | `verify-real --apply` | Technical part PASS (export of clean task == reference for states/events/landmarks/unknown, 0 flags); **PENDING_MANUAL**: reviewer sign-off of the agent-drafted reference / MediaPipe pre-labels |
| R06 seeded defect on replica | `verify-real --apply` | PASS: flags == expected (2, same root cause), negative window (talking on phone, 0–205) not flagged |
| R07 correction in real UI | `scripts/ui_smoke_qc01.py --root ...` | PASS: Playwright opens job at `?frame=241`, `phone_event` false→true, Save, export → event 216–275 confirmed, 0 flags, media hash unchanged |
| R08 repeatability + offline | `verify-real --apply` | PASS: reset ×2 equivalent with backups, rerun flags identical, offline rehearsal with in-process external-network block (0 attempts) |
| R09 teaching readiness | — | **PENDING_MANUAL** (60-min instructor rehearsal, student permission check) |

Real-media status: **PENDING_MANUAL** (not LIVE_READY). Synthetic demo regression after the v1.2 changes: `demo prepare`
byte-identical, offline and live rehearse PASS (56 s). Coach repo hidden tests: 13 passed.

## Show-style demo (2026-12-01, CVAT 2.75.1)

The demo is now shown, not annotated live. The class starts at checkpoint `review_ready` (`demo.class_start_checkpoint`);
hands-on UI work moved to student exploration E1–E7 (`STUDENT_LAB.md` §5.1).

| Check | Result |
|---|---|
| `python -m pytest -q` | 76 passed, 1 skipped (new: start checkpoint default/validation, D04 from UI show run) |
| `demo prepare` (synthetic) | byte-identical to the committed `demo/` |
| `scripts/ui_show_check.py` (synthetic) | PASS: 12 landmark + 11 state deep links show the right frame; track present; `eyes_closed_event` at 165 = false (review_ready) → true (corrected) |
| `scripts/ui_show_check.py --root ../instructor_private/demo` | PASS: 11 landmark + 8 state deep links; `phone_event` at 241 = false → true; landmark frame 8 (`real-vid01_f00288.png`) has no annotation (pre-label missed, shown as such) |
| `demo verify-real --apply` | R01–R04, R06–R08 PASS; R05, R09 PENDING_MANUAL; D04 PASS (was PENDING); D01, D02, D09 PENDING_MANUAL; overall PENDING_MANUAL |

## Real demo made class-ready (2026-12-06, CVAT 2.75.1)

| Check | Result |
|---|---|
| R05 sign-off | instructor checked task 72 at `corrected`; recorded in private `reference/review.yaml` (state_reference: approved) |
| Bug found by running the class commands on the private root | `export`/`normalize` used the student `data/manifests` (FileNotFoundError). Fixed in `load_config`: a config inside a `DEMO_ROOT` defaults `paths.manifests`/`paths.prepared` to that root; test added |
| Class command sequence (`demo/REAL_CLASS_SCRIPT.md` §2) on live CVAT | before 2 flags (EVENT_DURATION 216–240, EVENT_STATE_CONFLICT 241–275), after 0; compare 2 → 0, Rework (batch) → Release |
| `scripts/ui_smoke_qc01.py --root` / `scripts/ui_show_check.py --root` | PASS / PASS (re-run after `demo prepare`) |
| `demo verify-real --apply` | R01–R08 PASS; D01, D03–D08, D10 PASS; R09/D09, D02 PENDING_MANUAL; overall PENDING_MANUAL |
| `python -m pytest -q` | 77 passed, 1 skipped |

## Renderer moved to the coach repo (2026-12-06)

Students do not need to know how inputs are generated, and knowing the renderer lets one recover the truth from pixels.
`dms_lab/synth.py`, `demo/timelines/` and `scripts/build_fixtures.py` moved to the coach repo (`coach/synth.py`,
`coach/demo_timelines/`, `coach/build_fixtures.py`). The student repo keeps only `dms_lab/truth.py` (data structure),
a static SVG layout for the CVAT skeleton, and `tests/data/face_truths.json` (3 reference faces for unit tests).

| Check | Result |
|---|---|
| `python -m coach.demo_build` vs. previous `demo prepare` | byte-identical mp4, 12 anchors, 4 overlays, all snapshot payloads, offline fixtures, expected flags; only `clips.csv` (source = rendered mp4 + sha256) and `snapshots/index.json` (manifest hash) changed |
| `python -m coach.build_fixtures` | `fixtures/public` byte-identical |
| CVAT skeleton labels | identical (hash of `skeleton_labels`) |
| `python -m pytest -q` | 76 passed, 1 skipped (T25 moved to coach hidden tests) |
| `demo prepare`, `demo preflight --mode offline/live`, `demo rehearse --mode offline/live` | OK / 0 FAIL / PASS (live 58 s) |
| Bug fixed | `demo rehearse --mode live` reported FAIL after the show-style change because D04 was not a recognised non-blocking value; D04 is now `external` (checked by `scripts/ui_show_check.py`) |
| Student `prepare` on a generated group package (g01) | 3 clips CFR 30, 4 anchors per clip (12); a `synth:` source is refused |
| Real demo `demo prepare --root`, `rehearse --mode offline` | OK / PASS |

## Smaller group workload (2026-12-06)

Target: about 1 hour of annotation per member and 2.5–3 hours for the whole group (parallel work).
Each group now has 12 landmark images (4 per clip, all hard cases) instead of 36, and the landmark task is split into one
CVAT job per clip (`assignment.landmark_job_size`). The overlap replica covers clip c1 and its 4 images.

| Check | Result |
|---|---|
| `python -m pytest -q` | 76 passed, 1 skipped |
| `python -m dms_lab demo rehearse --mode offline` | PASS |
| Student `prepare` on regenerated g01 package | 3 clips CFR 30, 4 anchors per clip |
| Coach: hard-case coverage, same seed | 6/6 groups OK |
| Coach: hidden tests | 20 passed |
| Coach: grader on simulated submissions (g01) | good 96/96 auto, sloppy 57.93/96 |
| Coach: `provision --groups g01` dry-run | 6 tasks; landmark task 12 images, `-r2` 4 images |

Time estimates in `STUDENT_LAB.md` §3 are estimates, not measured on students.

## Real faces with ground truth: LaPa (2026-12-06)

Each landmark job now holds 3 synthetic hard cases and 1 real LaPa face (WFLW, chosen first, was withdrawn by its
authors). Real faces are graded on position only (within 0.08 × inter-ocular distance); the dataset has no per-point
visibility.

| Check | Result |
|---|---|
| `python -m pytest -q` | 76 passed, 1 skipped |
| `python -m dms_lab demo rehearse --mode offline` | PASS |
| Student `prepare` + `preflight --cvat off` on regenerated g01 package | 3 clips CFR 30, 3 anchors per clip; 3 real-face stills present; 0 FAIL |
| Coach: LaPa 106 → 50 mapping, 2,000 test faces | every ordering check 99.05–100 % |
| Coach: hard-case coverage, same seed | 6/6 groups OK |
| Coach: hidden tests | 20 passed |
| Coach: grader on simulated g01 | good 96/96 auto (real faces 150/150 points), sloppy 59.56/96 |

## Students create their own CVAT tasks (2026-12-06)

Each student forks into a private group repo, runs CVAT locally and creates the tasks of their own clip.

| What | Command | Result |
|---|---|---|
| Unit tests | `python -m pytest -q` | **80 passed, 1 skipped** (adds per-member plan, `tasks.json` merge on one host / replace on another host with a fake CVAT client, name-first clip mapping) |
| Per-member plan on the g01 package | `create-tasks --clips c1` / `--clips c1 --replica 2` / `--clips all` | c1: state + landmark task (3 synthetic + real `c1r`); r2: state + 3 synthetic images; `--clips c2 --replica 2` and `--clips c9` refused |
| Merge of exports from several machines | coach `simulate` + `normalize` on one member's zips, then on all six | one member: NOTE lists clips c2, c3 and 8 images not exported; merged folder: no note, 0 issues |
| Demo | `demo rehearse --mode offline` | PASS (offline fixture only — not a live round-trip) |
| Preflight | `preflight --cvat off` | 15 checks, 0 FAIL |

Not run: `create-tasks --clips ... --apply` against a real CVAT (dry-run only in this session).

Live check on CVAT 2.75.1 (localhost, 2026-12-06): `create-tasks --clips c1/c2/c3` and `--clips c1 --replica 2` with
`--apply` created 8 tasks and merged `tasks.json`; a re-run reused them (media verified); `export` → `normalize`
(0 issues) → `check` worked with job/frame links. Test projects deleted afterwards. Group repos are public now: only
`submission/` is committed, `data/` stays ignored.

## Self-explaining QC report (2026-12-06)

`report.html` now starts with "Cách đọc báo cáo này" (flag = review request, blocker/error/review, order of work,
review_log statuses, one root cause → several flags, link caveat) and ends with a per-rule table (meaning, what to look
at in CVAT, usual fix) for the rules present. Every rule in `RULES` has help text (unit test). Rendered from
`demo rehearse --mode offline` and checked in headless Chrome; samples in `examples/demo_offline/report_*.html`.
Tests: 81 passed, 1 skipped; demo rehearse offline PASS.
