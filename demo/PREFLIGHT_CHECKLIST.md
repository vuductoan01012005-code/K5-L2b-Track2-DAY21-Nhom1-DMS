# Preflight checklist (giảng viên, trước giờ dạy)

Ghi kết quả vào `REHEARSAL_LOG.md` (lệnh `demo rehearse` tự thêm một dòng; các bước tay ghi thêm bên dưới bảng).

## Tự động (lệnh)

| Gate | Lệnh | Pass khi |
|---|---|---|
| Môi trường + schema + manifest + CVAT | `python -m dms_lab demo preflight --mode live` | `0 FAIL` |
| D02 isolation (phần tự động) | `demo rehearse --mode live` | provision lần 2 dùng lại đúng ID, mọi task `day21-demo-*` |
| D03 round-trip | `demo rehearse --mode live` | import `CVAT 1.1` → export → normalize giống hệt (states/events/landmarks/unknown) |
| D05 temporal | `python -m pytest -q tests/test_temporal.py` | T09–T15 pass |
| D06 QC live | `demo rehearse --mode live` (+ `scripts/ui_smoke_qc01.py` qua UI) | QC-01 đúng rule/vị trí; sau sửa biến mất; không flag mới |
| D07 reset | `demo rehearse --mode live` | dry-run không đổi; apply 2 lần tương đương; task ngoài allowlist bị từ chối |
| D08 offline | `demo rehearse --mode offline` (tắt mạng) | flag khớp expected; report mở được |

## UI (gate D04) — demo trình chiếu, CVAT 2.75.1

Demo chỉ trình chiếu, nên D04 kiểm rằng mọi frame giảng viên sẽ mở đều mở được trên UI thật, đúng frame, có nhãn:

| Gate | Lệnh | Pass khi |
|---|---|---|
| D04 show | `python scripts/ui_show_check.py [--root <root>]` | mọi deep link `?frame=<n>` hiện đúng frame; state frame có track; trường QC-01 ở frame sửa = `false` (review_ready) rồi `true` (corrected) |
| D06 (UI) | `python scripts/ui_smoke_qc01.py [--root <root>]` | sửa QC-01 qua UI, Save, export, `check` khớp expected |

Hai script không lưu thông tin đăng nhập, chỉ đụng task `day21-demo*`, và trả demo về checkpoint bắt đầu buổi học.
`ui_show_check.py` còn sinh bộ ảnh `runs/<...>-ui-show/index.html` để xem lại trước buổi học và làm slide dự phòng.

Các thao tác gán tay (vẽ skeleton, group, outside/occluded, keyframe) không còn là việc của giảng viên: học viên tự
khám phá theo `STUDENT_LAB.md` mục 5.1.

## Thủ công (còn lại)

| # | Việc | Kiểm |
|---|---|---|
| 1 | Xem lại bộ ảnh `runs/<...>-ui-show/index.html` và cue sheet trên máy dạy (R09/D09; bản dữ liệu thật: ký `show_rehearsal_by/at` trong `reference/review.yaml`) | [ ] |
| 2 | Không cấp tài khoản học viên trên CVAT demo (học viên dùng CVAT trên máy mình) và không chia sẻ repo coach với học viên (D02) | [ ] |

## Còn chặn / giới hạn (xem `../BLOCKERS.md`)

* D01 với **media thật**: chưa có clip cabin được phép → demo dùng clip tổng hợp (`modality=synthetic_rgb`).
* Xem lại bộ ảnh show: làm tay. D02 chỉ còn phần tự động (học viên không có tài khoản trên CVAT demo).
* Schema v1.1 là đề xuất: cần giảng viên duyệt trước khi dùng cho project thật.

Ghi chú: `demo rehearse --mode live` tạo (một lần, dùng lại sau đó) hai task bản sao `day21-demo-rt-*` trong project demo
để thử import/export (D03). Không dùng hai task này để dạy.
