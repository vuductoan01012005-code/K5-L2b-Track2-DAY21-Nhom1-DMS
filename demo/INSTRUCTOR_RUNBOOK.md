# Day 21 — Runbook demo giảng viên (60 phút)

Tài liệu này dành cho giảng viên chạy demo DMS sau phần lý thuyết. Mọi frame trong bảng là frame thật của clip demo
`demo-vid01` (clip tổng hợp: tài xế hoạt hình, không có người thật, 16 s, CFR 30 fps, 480 frame, `task_frame = source_frame`).
Task ID và job ID **không** ghi ở đây: chúng được sinh khi provision và nằm trong `demo/runs/LIVE_CUE_SHEET.md`
(mở file đó cạnh runbook này).

Phiên bản đã kiểm: CVAT Community **2.75.1** (localhost:8080), Python 3.12, dms_lab 1.1.0, guideline `dms-lab-v1.1`.

---

## Kiểu demo: chỉ trình chiếu (show), học viên tự làm

Giảng viên **không gán nhãn trực tiếp** trong lớp. Mọi nhãn đã có sẵn trong checkpoint. Giảng viên mở đúng frame,
giải thích quyết định nhãn, chạy pipeline export → normalize → check → report, và cho xem lỗi QC-01 được sửa.
Các thao tác tay (vẽ skeleton, group, outside/occluded, keyframe, sửa flag) là bài tự khám phá của học viên:
xem [STUDENT_LAB.md](../STUDENT_LAB.md) mục 5.1.

Lớp bắt đầu ở checkpoint `review_ready` (cấu hình `demo.class_start_checkpoint`): nhãn đã xong, còn một lỗi gieo sẵn
(QC-01). Lệnh `provision`, `reset`, `verify-real` và các script UI đều trả demo về checkpoint này khi không ghi
`--checkpoint`.

## 0. Trước buổi học (tối hôm trước, khoảng 15 phút máy chạy + 15 phút xem lại)

Cần cả hai repo đặt cạnh nhau (`day21-dms-lab/` và `day21-dms-lab-coach/`, clone đúng tên thư mục này; repo coach là
private, giảng viên được mời), đã kích hoạt venv. Media demo
(`demo/media/`) không nằm trong git: render một lần trên máy giảng viên bằng repo coach (lệnh này tự chạy luôn
`demo prepare`). Sau đó chạy mọi lệnh từ thư mục gốc repo học viên:

```bash
(cd ../day21-dms-lab-coach && python -m coach.demo_build)   # render clip + 12 anchor + overlay + snapshot, rồi demo prepare
python -m dms_lab demo prepare                      # (chạy lại được) kiểm media + fixture offline + expected flags
python -m dms_lab demo preflight --mode live         # phải ra "0 FAIL"
python -m dms_lab demo provision --apply             # tạo/dùng lại task, nạp checkpoint review_ready, sinh LIVE_CUE_SHEET.md
python -m dms_lab demo rehearse --mode live          # D02, D03, D06, D07 tự động; ~1 phút; tự khôi phục trạng thái cũ
python -m dms_lab demo rehearse --mode offline       # D08: fallback không cần CVAT
python scripts/ui_show_check.py --chrome "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"   # D04: mở mọi frame trong cue sheet trên UI thật, chụp ảnh
python -m dms_lab demo reset --apply                 # về checkpoint bắt đầu buổi học (review_ready)
```

`ui_show_check.py` ghi `demo/runs/<thời điểm>-ui-show/index.html`: bộ ảnh chụp từng frame sẽ trình chiếu, kèm link
CVAT. Xem lại bộ ảnh này một lượt (gate R09/D09) và dùng nó làm slide dự phòng nếu CVAT hỏng giữa buổi.

Mở sẵn các tab:

1. `LIVE_CUE_SHEET.md` (URL job + frame).
2. CVAT: job của task `day21-demo-state-demo-vid01` và job của task `day21-demo-landmark-images`.
3. Thư mục `demo/media/overlays/` (overlay ID của CAL-01/02/03 và bản đảo ID sai).
4. Terminal ở thư mục repo.
5. Bộ ảnh `demo/runs/<...>-ui-show/index.html` (dự phòng).

Đặt tên thư mục chạy trong lớp, ví dụ `RUN=demo/runs/class-$(date +%Y%m%d)`; không ghi đè thư mục cũ.

## 1. Các checkpoint

| Checkpoint | State task (VID-01) | Landmark task (12 ảnh) | Dùng khi |
|---|---|---|---|
| `blank` | chưa có track | CAL-01 có 6/7 cụm (thiếu `moingoai`) | không dùng trong lớp; học viên tự gán trên task của nhóm |
| `prepared` | track đủ state; `eyes_closed_event=false` cả đoạn 150–240 | đủ 12 ảnh × 7 cụm | tuỳ chọn: cho xem "chưa gán event" |
| `review_ready` | như gold nhưng `eyes_closed_event=true` chỉ 150–164 (lỗi QC-01) | đủ | **bắt đầu buổi** |
| `corrected` | gold | đủ | phút 50–55: cho xem sau khi sửa |

Chuyển checkpoint: `python -m dms_lab demo reset --checkpoint <tên> --dry-run`, rồi `--apply`. Lệnh luôn sao lưu trạng
thái hiện tại vào `demo/backups/<thời điểm>/` trước khi ghi, chỉ đụng vào task trong `tasks.json` có tên `day21-demo-*`,
và kiểm lại sau khi khôi phục.

## 2. Hai file HTML dùng trong buổi

| File | Là gì | Ai xem |
|---|---|---|
| `$RUN/reports/before/report.html`, `.../after/report.html` | báo cáo của `check`: tóm tắt, bảng flag, link job/frame, mục "Cách đọc báo cáo này" và bảng giải thích từng luật | trình chiếu phút 47–58; học viên dùng chính file này với dữ liệu nhóm (mẫu: `examples/demo_offline/report_before.html`) |
| `demo/runs/<...>-ui-show/index.html` | bộ ảnh chụp UI CVAT ở từng frame của kịch bản, do `scripts/ui_show_check.py` sinh | chỉ giảng viên: tập dượt trước buổi và slide dự phòng khi CVAT hỏng; `demo/runs/` bị `.gitignore`, không có trong repo |

Trình chiếu `report.html` (phút 47–55), mở bằng trình duyệt: `open $RUN/reports/before/report.html` (Windows: `start`).

1. Dòng đầu: "Flags: 4 — blocker 0, error 2, review 2", `Accuracy: not_evaluated`. Nói: checker không có gold, flag là
   đề nghị kiểm tra (Q14).
2. Mở mục "Cách đọc báo cáo này": ba mức blocker / error / review và thứ tự xử lý. Nói học viên sẽ tự đọc mục này khi làm bài.
3. Bảng flag: chỉ hai dòng cam (`EVENT_DURATION` 150–164, `EVENT_STATE_CONFLICT` 165–240). Bấm tên luật để nhảy tới
   giải thích ở cuối trang. Nhấn mạnh: hai flag, **một** lỗi gốc.
4. Bấm "open job/frame" của dòng `EVENT_DURATION`: CVAT mở đúng frame 150. Ở chế độ offline link trỏ task giả, không
   mở được: chuyển sang bộ ảnh ui-show.
5. Hai dòng xanh (review): `VISIBILITY_MIN` ảnh 455 và `EVENT_DURATION` 466–479 (pending ở biên clip). Hỏi lớp:
   sửa hay ghi `false_positive`? Đáp án: `demo/expected/adjudication.yaml`.
6. Sau khi sửa (phút 50–55), mở `$RUN/reports/after/report.html`: còn 2 flag review, hết 2 flag error.

## 3. Kịch bản 60 phút (trình chiếu)

Cột "Học viên tự làm" trỏ tới bài tự khám phá trong `STUDENT_LAB.md` mục 5.1 (E1–E7). Giảng viên chỉ nói "phần này các
bạn tự làm trên task nhóm", không làm thay.

| Phút | Giảng viên mở / nói | Câu hỏi cho lớp (đáp án ở mục 5) | Học viên tự làm |
|---|---|---|---|
| 00–03 | Project `day21-demo-state`, `day21-demo-landmark`; file `demo/manifests/frame_map.csv` | Q1. Ảnh landmark lấy từ frame nào của video? | — |
| 03–10 | Overlay CAL-01, CAL-02, CAL-03 (`demo/media/overlays/`) | Q2. Vì sao không gán `mouth=yawn` khi khẩu trang che kín? Q3. Vì sao điểm trùng nhau ở CAL-03 chưa chắc sai? | — |
| 10–15 | Landmark job, frame 0 (CAL-01): bấm vào cụm `moingoai` cho lớp xem thứ tự điểm 30 → 31–35 → 36 → 37–41 và cùng group với face box | Đọc thứ tự điểm, chỗ bắt đầu | E1, E2 |
| 15–21 | Frame 9 (CAL-02): môi `outside` + `visibility_reason=mask`; điểm 12–13 `occluded` | Q4. Điểm mất căn cứ có được đặt (0,0) không? | E3 |
| 21–25 | Frame 4 (CAL-03): mi trên/dưới trùng. So với `CAL-03_swapped_15_21_WRONG.png` | Q5. Hai mí chạm nhau khác gì với hai cạnh cắt nhau? | — |
| 25–30 | State job: track `face_state`, frame 115 (head left, gaze mirror), 305 (head down, gaze other), 340 (phone) | Q6. Head down có phải gaze phone không? Q7. unknown khác false thế nào? | — |
| 30–36 | Frame 99–103 (blink), 150 (keyframe mắt `closed`, event true), 164 (event đang dừng sai), 241 (mắt `half`) | Q8. 150..240 dài bao nhiêu? Q9. Vì sao blink 4 frame vẫn `false`? Q10. 15 hay 16 frame thì đủ? | E4 |
| 36–40 | Frame 410 (outside), 420 (mask), 450 (tay che mắt phải), 466–479 (nhắm tới hết clip) | Q11. Có được nối event qua đoạn outside không? Q12. Event cắt ở biên clip ghi thế nào? | — |
| 40–43 | Export annotations-only (lệnh mục 4) vào `$RUN/exports/before/` | Q13. Vì sao không export kèm ảnh/video? | E5 |
| 43–47 | `normalize` rồi `check`. Mở `states.csv`, `events.csv`, `landmarks.csv` | Đối chiếu `task_frame`/`source_frame`; đọc rule ID | — |
| 47–50 | `report.html` theo các bước ở mục 2: tóm tắt, "Cách đọc báo cáo này", `EVENT_DURATION` 150–164 (error) + `EVENT_STATE_CONFLICT` 165–240, bấm tên luật và link job/frame | Q14. Flag là kết luận hay đề nghị kiểm tra? | — |
| 50–55 | Cho xem cách sửa: frame 165 → DETAILS → `eyes_closed_event` (một cú bấm + Save, hoặc `demo reset --checkpoint corrected --apply`). Export vào `$RUN/exports/after/`, normalize + check lại | Lỗi biến mất; 2 flag review còn lại phải phân xử | E6 |
| 55–58 | `python -m dms_lab demo compare --run $RUN`; mở `comparison.md`, `qc_summary.json` | Q15. Số flag giảm có chứng minh nhãn đúng hơn không? | E7 |
| 58–60 | Mở `STUDENT_LAB.md`: mục 3 (phân vai, ~3 giờ), 5.1 (tự khám phá), 3 clip + 12 ảnh/nhóm (9 tổng hợp + 3 ảnh thật LaPa), hạn 24 giờ, rubric | Nhóm biết phải nộp gì; không có gold | — |

Kết quả mong đợi của compare (đã kiểm offline và live): flag 4 → 2; resolved 2 (QC-01), new 0, remaining 2
(`EVENT_DURATION` review 466–479 = pending ở biên clip; `VISIBILITY_MIN` review ảnh 455 = điểm mắt phải ước lượng khi tay che).
Quyết định theo `demo/expected/adjudication.yaml`: before = **Rework (batch)** (1 lỗi gốc / 4 event = 25 % > 10 %),
after = **Release** trên mẫu demo. Nhấn mạnh: mẫu số event rất nhỏ; đây là minh họa, không phải tuyên bố chất lượng.

## 4. Lệnh trong lớp (copy/paste)

Export (annotations-only, không kèm ảnh) — hai cách, chọn một:

* UI: Tasks → task → Actions → Export task dataset → định dạng `CVAT for video 1.1` (task video) hoặc
  `CVAT for images 1.1` (task ảnh) → tắt "Save images" → tải file zip về `$RUN/exports/before/`.
* Lệnh (đọc `tasks.json`, không ghi gì lên server):

```bash
python -m dms_lab export --config demo/config/demo.yaml --out $RUN/exports/before
```

Normalize / check (đường dẫn nằm trong `demo/` nên CLI tự dùng `demo/config/demo.yaml`, không dùng config học viên):

```bash
python -m dms_lab normalize --input $RUN/exports/before --out $RUN/work/before
python -m dms_lab check     --input $RUN/work/before    --out $RUN/reports/before
# sửa trên CVAT, Save, export lại
python -m dms_lab export --config demo/config/demo.yaml --out $RUN/exports/after
python -m dms_lab normalize --input $RUN/exports/after  --out $RUN/work/after
python -m dms_lab check     --input $RUN/work/after     --out $RUN/reports/after
python -m dms_lab demo compare --run $RUN
```

Mất CVAT/mạng: `python -m dms_lab demo preflight --mode offline` rồi `python -m dms_lab demo rehearse --mode offline`;
mở `demo/runs/<...>-rehearse-offline/reports/`. Nói rõ đây là fixture tổng hợp, không phải round-trip CVAT; không chấm phần
GUI của học viên nếu họ chưa được làm thật, điều chỉnh hạn nộp nếu cần.

## 5. Câu hỏi và đáp án

| # | Đáp án |
|---|---|
| Q1 | `frame_map.csv` nối `image_name` ↔ `clip_id, source_frame, pts_ms`. Ảnh `demo-vid01_f00435.png` là frame 435 (14 500 ms). Task ảnh không tự biết điều này; manifest là hợp đồng. |
| Q2 | Khẩu trang kín: không thấy môi → `mouth=occluded`, `yawn_event=unknown`, `review_reason=occlusion`. Vải phồng không phải bằng chứng ngáp. |
| Q3 | Mắt nhắm/môi khép làm mi trên và mi dưới trùng nhau: điểm trùng là hợp lệ. Lỗi thật là đảo ID làm hai cạnh không kề nhau cắt nhau (overlay WRONG). |
| Q4 | Không. Điểm mất căn cứ là `outside` + `visibility_reason`; normalize ghi tọa độ rỗng (null), không bịa (0,0). |
| Q5 | Chạm nhau (touching/degenerate) không phải giao cắt thực sự (proper crossing). Thuật toán là bài bonus A, không phát. |
| Q6 | Không. Frame 305–334 head down, gaze `other` (nhìn đùi). `gaze=phone` chỉ khi xác nhận nhìn điện thoại (340–399). |
| Q7 | `unknown` = không quan sát được, không phải negative. Không đếm vào false, không nối event qua unknown. |
| Q8 | n = 240 − 150 + 1 = 91 frame = 91/30 s = 3,033 s. True tại 150, false tại 241. |
| Q9 | Blink 100–103 = 4 frame < 16: state `closed` đúng, nhưng chưa đạt định nghĩa event → `eyes_closed_event=false`. |
| Q10 | `>0,5 s` ở 30 fps: 15 frame = 0,5 s (không lớn hơn) → chưa đủ; 16 frame đạt. Yawn/phone `≥1 s`: 29 chưa đủ, 30 đủ. So sánh bằng số nguyên `n·den·2 > num`. |
| Q11 | Không. Outside 410–419 cắt mọi thuộc tính; normalize ghi unknown, không forward-fill. |
| Q12 | 466–479 chạm frame cuối: `partial_end=1`, 14 frame < 16 → `pending` (cần review), không phải positive, không phải negative. |
| Q13 | Export chỉ annotation: không phát tán ảnh mặt (kể cả với dữ liệu thật), file nhỏ, đủ cho normalize. |
| Q14 | Đề nghị kiểm tra. Reviewer mở đúng frame, xem bằng chứng rồi mới ghi `confirmed`/`false_positive`. |
| Q15 | Không. Chỉ so sánh được khi cùng manifest, cùng rule set, cùng mẫu; chỉ flag đã phân xử mới là lỗi; accuracy cần reference độc lập. |

### MET-01 — tính tay (nếu còn thời gian)

* EAR mắt trái frame 30 (CVAT coordinates): góc 14 = (257,5; 238,9), 18 = (299,5; 238,9) → rộng 42,0.
  Cặp (15,21): 231,4 → 244,9 = 13,5; cặp (17,19) = 13,5. EAR = (13,5 + 13,5) / (2 × 42,0) = **0,321**.
  Frame 99 (half) = 0,161; frame 200 (closed) = 0,0. Điểm không visible hoặc độ rộng ≈ 0 → EAR không hợp lệ.
* PERCLOS proxy trên gold VID-01: frame mắt hợp lệ 460 (480 − 10 outside − 10 tay che), closed 109 (4 blink + 91 + 14)
  → **23,7 %**, coverage 460/480 = 95,8 %, cửa sổ 16 s: chỉ là proxy cấp clip, không diễn giải như PERCLOS 60 s.
* tIoU gold 150..240 với pred 152..241 = 89/92; sai biên 2 và 1 frame → đạt B3 (≤ 3 frame).

## 6. Lỗi thường gặp

| Triệu chứng | Cách xử lý |
|---|---|
| `demo preflight --mode live` báo `NOT_PROVISIONED` | chạy `demo provision --apply` |
| `normalize` báo `BAD_FRAME_MAP` | export không thuộc task trong `tasks.json`/`frame_map.csv`; kiểm đúng task `day21-demo-*` |
| Sửa thuộc tính nhưng event chỉ kéo tới keyframe kế tiếp | CVAT giữ giá trị tới keyframe sau; snapshot demo chỉ có keyframe khi thuộc tính đổi, nên sửa 1 keyframe ở 165 là đủ |
| Ctrl+S không lưu trong trình duyệt headless | dùng nút **Save** trên thanh công cụ (đã kiểm) |
| `reset` từ chối task | task không nằm trong allowlist `tasks.json` hoặc tên không bắt đầu `day21-demo-` (đúng thiết kế) |
| Server lỗi giữa buổi | chuyển offline (mục 4) và trình chiếu bộ ảnh `runs/<...>-ui-show/index.html`; không sửa server trong giờ học |
