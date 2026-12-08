# Demo Day 21 trên dữ liệu thật (plan v1.2, mục 3.4 và 9.1.6)

Gói demo trong `demo/` dùng media tổng hợp, được commit công khai. Bản demo trên dữ liệu thật dùng **cùng code, cùng
lệnh**, nhưng nằm ở một root riêng **ngoài mọi repo git**: `../instructor_private/demo`. Code từ chối chạy nếu root
nằm trong một git work tree. Media, gold, preview, task ID và báo cáo đều ở trong root này, không bao giờ commit.

## 1. Nguồn đã duyệt (bản hiện tại)

| Nguồn | Dùng cho | Cách lấy | Giấy phép / quyền |
|---|---|---|---|
| Drive&Act, `a_column_driver/vp11/run2_2018-05-24-14-35-56.ids_5.mp4` | Clip chính `real-vid01`: NIR, 30 fps gốc, frame nguồn 14720–15199 (16,0 s) | `demo acquire --source driveact --apply`: chỉ đọc chỉ mục zip qua HTTP Range (13 KB), rồi tải đúng một member (52,7 MB), không tải cả archive 2,5 GB | Chỉ dùng cho nghiên cứu. Trích dẫn Martin et al., ICCV 2019. Giảng viên đã xác nhận giấy phép cho phép trình chiếu trong lớp (2026-12-06); không phát lại file. |
| VinUni DMS sample (Bài 3, `vinuni_data/DMS`) | 3 ảnh calibration CAL-01 (mặt rõ), CAL-02 (kính, chói NIR), CAL-03 (mắt nhắm), kèm GT lmk50 của khóa | `demo acquire --source vinuni_local --from-local ../vinuni_data/DMS/DMS_data_sample --apply` (tạo hard link, 0 byte tải) | Dữ liệu nội bộ khóa học. Chỉ dùng trên CVAT local và trình chiếu trong lớp. Hậu cảnh có người khác. Không rõ fps nguồn, nên chỉ dùng làm ảnh tĩnh. |
| NITYMED, YawDD, DMD 2026 | Dự phòng | Phải điền form hoặc đăng nhập. Agent không làm thay: lệnh trả về `BLOCKED_ACCESS`. Giảng viên tải bằng trình duyệt, sau đó chạy `--from-local <thư mục>` | Xem `config/demo_sources.catalog.yaml` |

Phê duyệt nằm trong `acquisition/sources.approved.yaml` của root private. Mỗi nguồn có các trường `permission_ref`,
`approved_by`, `expiry`, `allowed_actions` và `byte_budget`. Nếu thiếu một hành động trong danh sách, ví dụ `annotate`
hoặc `local_cvat`, `demo prepare` sẽ dừng.

## 2. Chuẩn bị (một lần, khoảng 10 phút máy chạy)

```bash
cd day21-dms-lab
R=../instructor_private/demo
python -m dms_lab demo acquire --root $R --source driveact --list-members        # inventory, không tải media
python -m dms_lab demo acquire --root $R --source driveact --selection $R/acquisition/selection.yaml --dry-run
python -m dms_lab demo acquire --root $R --source driveact --selection $R/acquisition/selection.yaml --max-download-mib 1024 --apply
python -m dms_lab demo acquire --root $R --source vinuni_local --from-local ../vinuni_data/DMS/DMS_data_sample --apply
python -m dms_lab demo inspect-media --root $R            # ffprobe theo PTS, decode toàn bộ, contact sheet, candidates.csv
python -m dms_lab demo prepare --root $R                  # cắt clip CFR30 và kiểm mapping bằng pixel; lần đầu dừng ở BLOCKED_REFERENCE
python scripts/prelabel_mediapipe.py $R/reference/prelabel_request.json   # env có mediapipe, chạy offline
python -m dms_lab demo prepare --root $R                  # snapshot, offline fixture, expected flags
python -m dms_lab demo preflight --root $R --mode offline
python -m dms_lab demo provision --root $R --dry-run
python -m dms_lab demo provision --root $R --apply        # project day21-demo-real-*
python -m dms_lab demo preflight --root $R --mode live
python -m dms_lab demo rehearse --root $R --mode live     # D02, D03, D06, D07
python scripts/ui_smoke_qc01.py --root $R                 # sửa QC-01 qua UI CVAT thật (Playwright)
python scripts/ui_show_check.py --root $R                 # D04: mở mọi frame cue sheet, chụp ảnh -> runs/<...>-ui-show/index.html
python -m dms_lab demo verify-real --root $R --dry-run
python -m dms_lab demo verify-real --root $R --apply      # R01–R09 -> reports/real_validation.json + REAL_DEMO_VALIDATION.md
```

Nếu chọn lại clip hoặc anchor trong `selection.yaml`, phải chạy lại `demo prepare`. Lệnh này dựng lại clip, mapping,
snapshot, expected flags và offline fixture. Sau đó chạy lại `verify-real`. Không dùng lại báo cáo của clip cũ.

## 3. Reference và duyệt (bắt buộc trước khi gọi là gold)

Demo chỉ trình chiếu, nên chỉ phần **state** cần người duyệt thành gold. Landmark anchor được trình chiếu đúng như
bản chất của nó: pre-label của model, chưa duyệt.

**Việc duyệt duy nhất (task 72, khoảng 10 phút):**

1. `python -m dms_lab demo reset --root $R --checkpoint corrected --apply`
2. Mở job của task 72 (link trong `runs/LIVE_CUE_SHEET.md`, mục "VID-01 frames to open").
3. Tua qua từng khoảng và xác nhận (task frame):
   - 0–205: nói điện thoại, máy áp tai, không nhìn máy (ca âm tính tương tự).
   - 216–275: nhìn màn hình điện thoại, 60 frame, nên `phone_event` = true.
   - 276–319: đặt máy vào hộc.
   - 344–479: cúi đầu, mí mắt hạ (`eye=half`, không phải nhắm).
   Event được suy ra theo luật v1.1, không chép từ nhãn activity của nguồn.
4. Nếu đúng: ghi `reviewed_by`, `reviewed_at`, `state_reference: approved` vào `reference/review.yaml`.
   Nếu sai biên: ghi frame đúng vào `notes`, đặt `state_reference: changes_requested`; agent sửa
   `reference/state_reference.yaml` rồi chạy lại `demo prepare` và `verify-real`.
5. `python -m dms_lab demo reset --root $R --apply` (về checkpoint bắt đầu buổi học).

Khi chưa ký, R05 và D01 giữ `PENDING_MANUAL`.

**Landmark (task 73) không cần gán tay:**

- CAL-01..03 (frame 0–2) dùng GT của khóa (VinUni).
- Anchor clip (frame 3–10) là pre-label MediaPipe, mapping 478→50 học từ GT VinUni, sai số trung vị khoảng 5 px trên
  ảnh 1072 px. Trình chiếu với nhãn "pre-label, chưa duyệt" (`landmarks_clip_anchors: prelabel_shown`).
- Đây là tư liệu tốt cho lớp: mọi điểm đang để `visible`, kể cả chỗ tay hoặc điện thoại che (frame 3–5, video 20/80/160).
  Anchor frame 8 (`real-vid01_f00288.png`, quay đầu khi đặt máy) model không bắt được mặt nên trống. Hỏi lớp: điểm nào
  phải đổi sang `occluded`, và vì sao không được tin pre-label. Học viên tự sửa trên task của nhóm (E3).
- Chỉ đặt `landmarks_clip_anchors: approved` nếu sau này có người sửa tay từng điểm.

## 4. Dùng trong lớp

Kịch bản 60 phút, lệnh và đáp án: **[REAL_CLASS_SCRIPT.md](REAL_CLASS_SCRIPT.md)**.


- Lớp bắt đầu ở checkpoint `review_ready`. Giảng viên chỉ trình chiếu; không gán nhãn trực tiếp.
- Lỗi seed QC-01 trên clip thật: `phone_event` = true chỉ ở 216–240 (25 frame, ít hơn 30 frame = 1 s), trong khi bằng
  chứng `gaze=phone` kéo dài 216–275.
  - Checker báo `EVENT_DURATION` ở [216, 240] và `EVENT_STATE_CONFLICT` ở [241, 275]. Hai flag này cùng một root cause.
  - Cho xem cách sửa: mở job ở `?frame=241`, đặt `phone_event` = true, Save (hoặc
    `demo reset --root $R --checkpoint corrected --apply`), export lại. Sau đó còn 0 flag và event 216–275 ở trạng
    thái confirmed.
- Ca âm tính cần chỉ cho học viên ở frame 20: đang cầm điện thoại nhưng không nhìn máy, nên `phone_event` = false.
- `runs/LIVE_CUE_SHEET.md` của root private chứa task/job ID thật và link từng frame. File này được tạo khi provision.
- Calibration: dùng `media/overlays/CAL-0x_ids.png` (ID điểm trên ảnh GT VinUni).
- Các ca chưa có dữ liệu thật (`NOT_COVERED_REAL`): khẩu trang, kính râm, ngáp, event mắt nhắm trong video, phone sát
  ngưỡng 29/30. Các ca này vẫn demo bằng gói tổng hợp `demo/`.

## 5. Trạng thái

`verify-real --apply` (2026-12-06, CVAT 2.75.1), sau khi giảng viên duyệt state (R05):
- PASS: R01–R08; D01, D03–D08, D10.
- PENDING_MANUAL lúc đó: R09/D09 (đã ký sau đó, 2026-12-06) và D02 (kiểm quyền tài khoản học viên).
- Từ 2026-12-06 học viên dùng CVAT trên máy mình, không có tài khoản trên CVAT demo: D02 chỉ còn phần tự động.
  Chạy lại `verify-real --apply` để cập nhật trạng thái tổng.

Trạng thái tổng ghi lần cuối là **PENDING_MANUAL**; chưa gọi LIVE_READY khi chưa chạy lại `verify-real --apply`. Chi tiết nằm trong `REAL_DEMO_VALIDATION.md` của root
private.
