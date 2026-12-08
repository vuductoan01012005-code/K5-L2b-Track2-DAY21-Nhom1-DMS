# Cue card — Day 21 demo (1 trang, kiểu trình chiếu)

Bắt đầu ở checkpoint `review_ready` (nhãn có sẵn). Giảng viên mở và giải thích, không gán tay; học viên tự làm E1–E7 (`STUDENT_LAB.md` mục 5.1).

**URL thật:** `demo/runs/LIVE_CUE_SHEET.md` (sinh khi `demo provision --apply`). Định dạng URL đã kiểm trên CVAT 2.75.1:
`http://<host>/tasks/<task>/jobs/<job>?frame=<n>`.

| Phút | Mở | Frame | Nói |
|---|---|---|---|
| 00 | project `day21-demo-*`, `frame_map.csv` | — | ảnh ↔ frame video qua manifest |
| 03 | overlays CAL-01/02/03 | 30 / 435 / 200 | evidence vs unknown; điểm trùng hợp lệ |
| 10 | landmark job | task frame 0 | chỉ cụm `moingoai` có sẵn: 30 → 31..35 → 36 → 37..41, cùng group (E1, E2) |
| 15 | landmark job | task frame 9 | mask: môi outside + reason, 12–13 occluded |
| 21 | landmark job + overlay WRONG | task frame 4 | chạm ≠ cắt |
| 25 | state job | 115 / 305 / 340 | mirror; head down ≠ phone; phone |
| 30 | state job | 100–103, 150, 241 | blink false; true 150, false 241; 91 frame |
| 36 | state job | 410 / 420 / 450 / 466 | outside cắt; mask; tay che; pending biên clip |
| 40 | export | — | annotations-only (E5) |
| 43 | `normalize` → `check` | — | rule ID, task_frame/source_frame |
| 47 | `report.html` | 150–164, 165–240 | flag = đề nghị kiểm |
| 50 | state job | **165** | cho xem sửa: `eyes_closed_event=true` → **Save** (hoặc `reset --checkpoint corrected`) → export after (E6) |
| 55 | `demo compare --run $RUN` | — | 4 → 2 flag; Rework (batch) → Release trên mẫu |
| 58 | `STUDENT_LAB.md` | — | mục 3 phân vai (~3 giờ); 5.1 tự khám phá; 3 clip + 12 ảnh (3 ảnh thật LaPa), 24 h, overlap, bonus |

```bash
python -m dms_lab demo reset --apply                                  # về review_ready (bắt đầu buổi)
python -m dms_lab demo reset --checkpoint corrected --apply         # cho xem sau khi sửa
python -m dms_lab export --config demo/config/demo.yaml --out $RUN/exports/before
python -m dms_lab normalize --input $RUN/exports/before --out $RUN/work/before
python -m dms_lab check --input $RUN/work/before --out $RUN/reports/before
python -m dms_lab demo compare --run $RUN
```

**Fallback:** bộ ảnh `demo/runs/<...>-ui-show/index.html` (chụp từ UI thật bằng `scripts/ui_show_check.py`) + `python -m dms_lab demo rehearse --mode offline` (fixture tổng hợp — nói rõ, không phải round-trip live).
