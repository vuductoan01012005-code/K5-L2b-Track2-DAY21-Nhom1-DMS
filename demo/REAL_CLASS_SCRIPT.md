# Day 21 — Kịch bản demo 60 phút trên dữ liệu thật (trình chiếu)

Dùng cho buổi học khi chiếu clip cabin thật `real-vid01` (Drive&Act, NIR, 30 fps, 480 frame). Chuẩn bị và kiểm tra:
[REAL_MEDIA_RUNBOOK.md](REAL_MEDIA_RUNBOOK.md). Task ID, job ID và link từng frame nằm trong
`../instructor_private/demo/runs/LIVE_CUE_SHEET.md` (không commit). Mở file đó cạnh kịch bản này.

Nguyên tắc:

- Giảng viên chỉ trình chiếu: mở nhãn có sẵn, giải thích, chạy pipeline. Không gán nhãn trực tiếp.
- Học viên tự làm các thao tác tay sau buổi học: `STUDENT_LAB.md` mục 5.1 (E1–E7).
- Clip thật chỉ có một sự kiện (phone). Các ca chưa có dữ liệu thật (khẩu trang, kính râm, ngáp, mắt nhắm theo thời
  gian, ngưỡng 15/16 và 29/30 frame) chiếu bằng demo tổng hợp `demo/` ở hai đoạn ghi rõ "[tổng hợp]".
- Dữ liệu chỉ dùng cho nghiên cứu (trích dẫn Martin et al., ICCV 2019). Chỉ chiếu trên CVAT local. Không phát file
  ảnh/video cho học viên và không đưa lên dịch vụ ngoài.

## 0. Trước giờ học (khoảng 10 phút)

```bash
cd day21-dms-lab
R=../instructor_private/demo
python -m dms_lab demo preflight --root $R --mode live       # phải ra "0 FAIL"
python -m dms_lab demo reset --root $R --apply               # checkpoint review_ready (bắt đầu buổi)
python -m dms_lab demo reset --apply                         # demo tổng hợp, cũng về review_ready
RUN=$R/runs/class-$(date +%Y%m%d)                            # thư mục của buổi học, không ghi đè
```

Mở sẵn các tab:

1. `$R/runs/LIVE_CUE_SHEET.md`.
2. CVAT: job state (task `day21-demo-real-state-real-vid01`) và job landmark (task `day21-demo-real-landmark-images`).
3. `$R/media/overlays/` (CAL-01/02/03 có ID điểm).
4. Job của demo tổng hợp (`demo/runs/LIVE_CUE_SHEET.md`), cho hai đoạn [tổng hợp].
5. Bộ ảnh dự phòng: `$R/runs/<mới nhất>-ui-show/index.html`.
6. Terminal ở thư mục repo.

## 1. Kịch bản

| Phút | Mở | Nói / chỉ cho lớp | Câu hỏi (đáp án mục 3) | Học viên tự làm |
|---|---|---|---|---|
| 00–04 | `$R/manifests/frame_map.csv`, `source_map.csv` | Nguồn, giấy phép, camera NIR. Clip cắt từ frame nguồn 14720–15199, không resample: `task_frame = source_frame − 14720` | Q1 | — |
| 04–10 | Overlay CAL-01, CAL-02, CAL-03; landmark job frame 0–2 | GT của khóa: 7 cụm, 50 ID. CAL-02: kính chói NIR. CAL-03: mắt nhắm, điểm mi trùng nhau | Q2, Q3 | E1, E2 |
| 10–16 | Landmark job frame 3, 4, 5 (video 20, 80, 160) và frame 8 (video 288) | Camera gắn cột A nên mặt nằm nghiêng trong ảnh và nhỏ. Đây là **pre-label MediaPipe, chưa duyệt**. Mọi điểm đang `visible`, kể cả chỗ tay và điện thoại che. Frame 8: model không bắt được mặt khi quay đầu, nên trống | Q4, Q5 | E3 |
| 16–19 | [tổng hợp] landmark job frame 9 (CAL-02 khẩu trang) | Môi `outside` + `visibility_reason=mask`; điểm 12–13 `occluded`. Clip thật không có ca này | Q6 | E3 |
| 19–27 | State job frame 20, 205, 216, 275, 276 | 0–205: cầm máy áp tai, nói, mắt không nhìn máy. 216–275: nhìn màn hình. 276–319: đặt máy vào hộc | Q7, Q8 | E4 |
| 27–31 | State job frame 344, 400, 479 | Cúi đầu, mí hạ: `eye=half`, không phải `closed` | Q9 | — |
| 31–35 | [tổng hợp] state job frame 100–103, 150, 241, 466 | Blink 4 frame vẫn `false`; 15 frame chưa đủ, 16 frame đủ; event chạm biên clip là `pending` | Q10 | E4 |
| 35–38 | State job frame 216, 240, 241 (checkpoint `review_ready`) | "Nhãn của một annotator": `phone_event` chỉ true 216–240 | — | — |
| 38–41 | Export annotations-only (lệnh mục 2) | Không kèm ảnh/video | Q11 | E5 |
| 41–45 | `normalize`, `check`; mở `states.csv`, `events.csv` | `events.csv`: phone 216–240, 25 frame | — | — |
| 45–49 | `$RUN/reports/before/report.html`, bấm link | `EVENT_DURATION` 216–240 (25 frame < 30) và `EVENT_STATE_CONFLICT` 241–275. Hai flag, cùng một nguyên nhân | Q12, Q13 | E6 |
| 49–53 | State job `?frame=241` | Cho xem cách sửa: DETAILS → `phone_event` = `true` → **Save**. Hết giờ thì chạy `demo reset --root $R --checkpoint corrected --apply` và nói rõ | — | E6 |
| 53–57 | Export after, normalize, check, `demo compare` | 2 → 0 flag (resolved 2, new 0). Quyết định before **Rework (batch)**, after **Release** | Q14, Q15 | E7 |
| 57–60 | `STUDENT_LAB.md` mục 5.1 và 6 | Việc nhóm phải làm, hạn 24 giờ, không có gold | — | — |

Sau buổi học: `python -m dms_lab demo reset --root $R --apply` (về `review_ready`).

## 2. Lệnh trong lớp (copy/paste)

```bash
python -m dms_lab export    --config $R/config/demo.yaml --out $RUN/exports/before
python -m dms_lab normalize --input $RUN/exports/before --out $RUN/work/before
python -m dms_lab check     --input $RUN/work/before    --out $RUN/reports/before
# sửa trên CVAT (frame 241) và Save, hoặc: python -m dms_lab demo reset --root $R --checkpoint corrected --apply
python -m dms_lab export    --config $R/config/demo.yaml --out $RUN/exports/after
python -m dms_lab normalize --input $RUN/exports/after  --out $RUN/work/after
python -m dms_lab check     --input $RUN/work/after     --out $RUN/reports/after
python -m dms_lab demo compare --root $R --run $RUN
```

`normalize` và `check` tự nhận config của root private khi đường dẫn nằm trong `$R` (dòng `(auto) demo root detected`).
Kết quả đã chạy thử (2026-12-06): before 2 flag (error 2), after 0 flag; compare `flags 2 -> 0 (resolved 2, new 0,
remaining 0); decision before=Rework (batch) after=Release`.

Mất CVAT giữa buổi: chiếu bộ ảnh `$R/runs/<mới nhất>-ui-show/index.html` và report của lần chạy thử
(`$R/runs/class-dryrun-*/reports/`). Nói rõ đây là kết quả đã chạy trước, không phải chạy trực tiếp.

## 3. Câu hỏi và đáp án

| # | Câu hỏi | Đáp án |
|---|---|---|
| Q1 | Ảnh `real-vid01_f00224.png` là frame nào của video nguồn? | Frame nguồn 14944 (= 14720 + 224). Task ảnh không tự biết điều này; manifest `frame_map.csv` là hợp đồng. |
| Q2 | Kính chói NIR che mắt ở CAL-02: điểm mắt `visible` hay `occluded`? | Nếu không thấy mép mi thật thì `occluded` và đặt theo ước lượng; không đánh `visible` chỉ vì đoán được hình dạng. |
| Q3 | Điểm mi trên và mi dưới trùng nhau ở CAL-03 có sai không? | Không. Mắt nhắm làm hai mí chạm nhau, điểm trùng là hợp lệ. Lỗi thật là đảo ID làm hai cạnh cắt nhau. |
| Q4 | Pre-label đặt mọi điểm `visible`. Ở frame 3–5 (video 20/80/160), điểm nào phải đổi? Mặt nằm nghiêng thì thứ tự điểm có đổi không? | Điểm bị tay hoặc điện thoại che (vùng má và khoé miệng phía tay cầm máy) phải là `occluded`. Model không biết khái niệm che khuất theo guideline của ta. Thứ tự ID theo giải phẫu (trái/phải của tài xế), không theo trục ảnh, nên không đổi khi ảnh xoay. |
| Q5 | Frame 8 không có nhãn. Có được bỏ qua không? | Không. Model bỏ sót không có nghĩa là không có mặt. Annotator phải gán tay, hoặc đánh dấu cần review nếu không đủ căn cứ. |
| Q6 | Khẩu trang che môi: đặt điểm môi ở (0,0) được không? | Không. Dùng `outside` + `visibility_reason=mask`; normalize ghi tọa độ rỗng. |
| Q7 | Frame 20: tài xế đang cầm điện thoại. `phone_event` là gì? | `false`. Guideline v1.1: phone event dựa trên `gaze=phone` (nhìn vào máy). Áp máy vào tai để nói là ca âm tính tương tự. |
| Q8 | Đoạn 216–275 dài bao nhiêu? Có đủ thành event không? | 275 − 216 + 1 = 60 frame = 2,0 s ≥ 1 s, đủ. Event true ở 216, false ở 276 (end + 1). |
| Q9 | Frame 344–479 mắt gần nhắm. Có phải `eyes_closed_event` không? | Không. Tài xế cúi nhìn xuống, mí hạ nhưng còn hở: `eye=half`. Không có bằng chứng `closed` thì không có event. |
| Q10 | [tổng hợp] Blink 4 frame có phải event không? 15 hay 16 frame thì đủ? | Không (4 < 16). `>0,5 s` ở 30 fps: 15 frame = 0,5 s chưa đủ, 16 frame đủ. Phone/yawn `≥1 s`: 29 chưa đủ, 30 đủ. |
| Q11 | Vì sao export không kèm ảnh/video? | Không phát tán ảnh mặt người thật; file nhỏ; normalize chỉ cần annotation và manifest. |
| Q12 | Report có 2 flag. Có mấy lỗi? | Một lỗi gốc (QC-01): event dừng sớm ở 240. `EVENT_STATE_CONFLICT` 241–275 là hệ quả. Đếm một lần khi tính tỉ lệ lỗi. |
| Q13 | Flag là kết luận hay đề nghị kiểm tra? | Đề nghị kiểm tra. Reviewer mở đúng frame, xem bằng chứng, rồi mới ghi `confirmed` hoặc `false_positive`. |
| Q14 | Before là Rework (batch) vì sao? | Tầng event có 1 lỗi đã xác nhận trên 1 event = 100 % > 10 %. |
| Q15 | After là Release. Vậy bộ nhãn đã đúng? | Chưa chắc. Mẫu chỉ có 1 event. Tầng landmark báo 0/500 lỗi chỉ vì chưa ai duyệt pre-label, không phải vì nó đúng. Số flag giảm không chứng minh độ chính xác; cần reference độc lập. |
