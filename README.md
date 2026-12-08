# Day 21 — DMS Annotation & Quality Lab

Repo học viên + gói demo giảng viên cho Day 21 (Driver Monitoring System: gán nhãn trạng thái/sự kiện và 50 điểm mốc
khuôn mặt, kiểm tra chất lượng trước khi release).

| Tài liệu | Dành cho |
|---|---|
| [STUDENT_LAB.md](STUDENT_LAB.md) | Bước 0, setup Windows/macOS/Linux, guideline nhãn, quy trình và rubric |
| [CHECKPOINTS.md](CHECKPOINTS.md) | Các mốc làm bài và cách tự kiểm |
| [RULES.md](RULES.md) | Quy tắc làm nhóm, dữ liệu và gán nhãn |
| [SUBMISSION.md](SUBMISSION.md) | Tên repo, tệp cần nộp, tag và hạn nộp |
| [INSTRUCTOR_RUNBOOK.md](INSTRUCTOR_RUNBOOK.md) → [demo/INSTRUCTOR_RUNBOOK.md](demo/INSTRUCTOR_RUNBOOK.md) | kịch bản demo 60 phút, lệnh, câu hỏi + đáp án |
| [demo/QUICK_REFERENCE.md](demo/QUICK_REFERENCE.md), [demo/PREFLIGHT_CHECKLIST.md](demo/PREFLIGHT_CHECKLIST.md) | cue card, checklist trước giờ dạy |
| [demo/REAL_MEDIA_RUNBOOK.md](demo/REAL_MEDIA_RUNBOOK.md) | demo trên dữ liệu thật (plan v1.2): acquire, inspect, prepare, pre-label, review, verify-real R01–R09 |
| [demo/REAL_CLASS_SCRIPT.md](demo/REAL_CLASS_SCRIPT.md) | kịch bản 60 phút trình chiếu trên clip thật, lệnh, câu hỏi + đáp án |
| [fixtures/README.md](fixtures/README.md) | fixture tổng hợp sạch/lỗi để luyện đọc flag |
| [AGENTS.md](AGENTS.md) | quy tắc cho coding agent |
| [BLOCKERS.md](BLOCKERS.md) | những gì chưa thể nghiệm thu và vì sao |
| [TEST_RESULTS.md](TEST_RESULTS.md) | kết quả test/rehearsal đã chạy thật |

Mỗi nhóm [fork repo gốc và clone](STUDENT_LAB.md#bước-0--fork-và-clone-repo), đặt tên theo [quy ước Day 21](SUBMISSION.md#tên-repo)
và nộp link fork public có tag `day21-submission` qua LMS trước [hạn nộp](SUBMISSION.md#hạn-và-kênh-nộp).

Lời giải mẫu, gold của các nhóm, sinh đề theo seed bí mật và chấm tự động nằm ở repo riêng **day21-dms-lab-coach**
(không phát cho học viên).

## Bắt đầu theo vai trò

| Bạn là | Đọc | Việc đầu tiên |
|---|---|---|
| Học viên | [Bước 0](STUDENT_LAB.md#bước-0--fork-và-clone-repo) | Fork, clone về máy, chạy CVAT cục bộ và giải nén gói đề do Coach phát |
| Giảng viên (demo) | [demo/INSTRUCTOR_RUNBOOK.md](demo/INSTRUCTOR_RUNBOOK.md), [demo/PREFLIGHT_CHECKLIST.md](demo/PREFLIGHT_CHECKLIST.md) | clone repo này vào `day21-dms-lab/` và repo coach (private) vào `day21-dms-lab-coach/` cạnh nhau, `python -m coach.demo_build` (render media demo), rồi `demo preflight` / `provision` |
| Giảng viên (dữ liệu thật) | [demo/REAL_MEDIA_RUNBOOK.md](demo/REAL_MEDIA_RUNBOOK.md), [demo/REAL_CLASS_SCRIPT.md](demo/REAL_CLASS_SCRIPT.md) | root private `../instructor_private/demo`, `demo verify-real` |
| Lab coach | README của repo **day21-dms-lab-coach** | phát gói nhóm có sẵn, chấm bài |

## Dữ liệu và quyền

Video và phần lớn ảnh trong lab là **tổng hợp**: một tài xế hoạt hình do nhóm giảng dạy render sẵn và phát trong gói của
nhóm, không có người thật, `modality=synthetic_rgb` hoặc `simulated_gray` (không bao giờ gọi là NIR). Nhờ vậy gold chính
xác tuyệt đối và được phép phân phối. Mỗi nhóm có thêm 3 ảnh mặt người thật nguyên bản từ dataset công khai **LaPa**
(giấy phép: phi thương mại, cho phép giảng dạy), kèm `data/ATTRIBUTION.md`; chỉ dùng trong bài lab, không phát lại.
Repo không chứa và không tự tải dữ liệu khuôn mặt thật. Manifest `clips.csv` bắt buộc có `license_id` và
`permission_ref`; thiếu quyền → `NO_PERMISSION` (blocker). Không commit `.env`, phiếu đồng ý hay tên thật.

## Cài đặt và kiểm tra

Làm theo [hướng dẫn setup](STUDENT_LAB.md#2-bạn-nhận-được-gì). Mỗi thành viên chạy CVAT trên máy mình và tạo task cho
phần việc được giao. Trước khi tạo task, chạy `python -m dms_lab preflight --cvat on` và kiểm tra có `0 FAIL`.
Xem [kết quả thử nghiệm](TEST_RESULTS.md) để biết môi trường đã kiểm.

## CLI

| Lệnh | Việc | Ghi |
|---|---|---|
| `preflight` | Python, thư viện, FFmpeg, schema, dữ liệu và CVAT | chỉ đọc. Dùng `--cvat on` để lỗi kết nối hoặc tài khoản CVAT trả mã lỗi. |
| `labels` | sinh `config/cvat_*_labels.json` từ YAML | không hard-code ID server |
| `prepare` | kiểm hash/CFR của media trong gói nhóm, trích anchor, ghi `frame_map.csv` | idempotent, không ghi đè raw, không tải mạng |
| `create-tasks` | tạo/dùng lại project + task tiền tố `day21-demo`/`day21-gXX`; `--clips c1` = task của một thành viên (state + landmark của clip đó), `--replica 2` = bản overlap | dry-run mặc định; `--apply`; không trùng, không xoá; chạy nhiều lần trên cùng CVAT thì gộp vào `tasks.json` |
| `export` | tải annotations-only mọi task trong `tasks.json` | chỉ đọc phía server; không ghi đè file |
| `normalize` | XML/zip CVAT → `states/landmarks/faces/events/unknown.csv` + `normalization_report.json` | fail-closed khi không map được frame |
| `check` | luật QC nền → `issues.csv`, `summary.json`, `report.html` | exit 0 / 2 (blocker) / 1 (lỗi chạy); `--rule`, `--format` |
| `compare` | chỉ số giữa hai thư mục chuẩn hóa (đồng thuận hoặc so reference) | `--intersect` cho phần overlap |
| `qc` | Release / Hold / Rework từ số lỗi đã xác nhận theo tầng (`--before` cho before/after, `--out`); `--form-template` sinh phiếu QC | mẫu số từng tầng riêng |
| `demo prepare/preflight/provision/reset/rehearse/compare` | workflow giảng viên | xem runbook |
| `demo acquire/inspect-media/verify-real` | dữ liệu thật cho demo (root private ngoài git) | dry-run mặc định; xem demo/REAL_MEDIA_RUNBOOK.md |

Luật QC nền: `SCHEMA_ENUM, MISSING_FIELD, DUPLICATE_POINT_ID, MISSING_POINT_ID, INVALID_COORD, BAD_GROUP,
OUT_OF_FRAME_VISIBLE, BAD_FRAME_MAP, MISSING_DRIVER, NO_PERMISSION, OUTSIDE_REASON, VISIBILITY_MIN, EVENT_RANGE,
EVENT_DURATION, EVENT_OVERLAP, EVENT_UNKNOWN, EVENT_STATE_CONFLICT, EYE_AGGREGATE_MISMATCH` + `UNKNOWN_NO_REASON,
REVIEW_FLAG, MULTIPLE_DRIVER, EXPORT_COVERAGE, EXPORT_CONFLICT, DELETED_FRAME`. Mỗi issue có ID ổn định
(rule + clip + face + frame + point + field), không chứa ảnh hay token; HTML được escape.

## Hành vi CVAT 2.75.1 đã kiểm chứng (dùng trong adapter)

* Export `CVAT for video 1.1`: frame trong XML là frame tuyệt đối của task, kể cả khi export từng job (`<meta><job>` có
  `start_frame/stop_frame`); frame bị xoá chỉ biến mất (không có cờ) → normalizer ghi `DELETED_FRAME`, không forward-fill;
  sau keyframe `outside` các frame bị bỏ qua.
* Keyframe `outside` vẫn mang giá trị thuộc tính trước đó; export lặp lại thuộc tính bất biến (`role`, `driver_id`) trên từng box.
* Skeleton ở shape mode giữ `outside`/`occluded` từng điểm và `group_id`; điểm outside vẫn có tọa độ vô nghĩa → normalizer
  ghi null.
* Import `CVAT 1.1` rồi export lại cho dữ liệu chuẩn hóa giống hệt (rehearse D03), trừ cờ keyframe nội bộ.
* URL UI `/tasks/<task>/jobs/<job>?frame=<n>` mở đúng frame (đọc mã `annotation-page.tsx` và kiểm bằng trình duyệt).
* Tạo issue: `POST /api/issues {job, frame, position, message}` (dùng trong lời giải bonus D ở repo coach).

## Cấu trúc

```text
config/        lab.yaml, taxonomy.v1.1.yaml, skeleton50.yaml, cvat_*_labels.json (sinh), sources.example.yaml
dms_lab/       CLI + truth (cấu trúc dữ liệu), prepare, cvat_api/adapter/build/xml, normalize, base_checks, report, metrics, qc, demo
               student_extensions/ (giao diện bonus, không có thuật toán)
demo/          gói demo giảng viên: config, manifests, snapshots, offline, expected, runbook (runs/ bị ignore)
fixtures/      fixture tổng hợp public + expected
tests/         T01–T05, T09–T17, T20–T21, T24–T26 + unit; test live bật bằng DMS_LIVE=1
scripts/       ui_smoke_qc01.py, ui_show_check.py, prelabel_mediapipe.py
examples/      output mẫu thật của demo offline
```

## Sao lưu và an toàn

* `normalize`/`check` không bao giờ sửa export gốc.
* Lệnh ghi lên CVAT (`create-tasks`, `demo provision`, `demo reset`) đều dry-run mặc định, chỉ chạm tên `day21-*`;
  `demo reset` sao lưu trạng thái hiện tại vào `demo/backups/` trước khi ghi và kiểm lại sau khi ghi.
* Token đọc từ env/.env, không ghi log. Báo cáo không chứa ảnh.
* `data/`, `exports/`, `work/`, `reports/` và `qc/` là thư mục làm việc đã được Git bỏ qua. Đưa nhãn và báo cáo
  cần chấm vào `submission/` theo [hướng dẫn nộp](SUBMISSION.md). Ảnh, video, gói đề và thông tin đăng nhập ở lại trên máy.

## Giới hạn

Schema v1.1 là đề xuất cần giảng viên duyệt; media tổng hợp không đại diện cho NIR/khuôn mặt thật; checker chỉ báo flag,
không đo accuracy (`accuracy: not_evaluated`). Chi tiết: [BLOCKERS.md](BLOCKERS.md).

## Góp ý bài lab (30 giây)

Chọn **L3 · Day21** và **Track 2**. Ghi chỗ chưa rõ hoặc đề xuất cải thiện. [Mở form góp ý](https://docs.google.com/forms/d/e/1FAIpQLSd8Mh7YkGEn-hnaePgbli4KqJ8-rkzCrFOIjr3YyCcrDs1UHA/viewform)
