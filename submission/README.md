
# Day 21 – DMS | Group G01

## 1. Thông tin nhóm

- **Project:** Driver Monitoring System (DMS)
- **Group:** G01
- **Members:** 2
- **Toolkit:** `dms_lab`

## 2. Cấu trúc dữ liệu

| Folder | Description |
|---|---|
| `data/` | Dataset và manifests |
| `exports/` | Annotation exports: before, after, overlap |
| `work/` | Dữ liệu sau normalize |
| `reports/` | Kết quả kiểm tra annotation |
| `qc/` | Review log, agreement và QC |
| `submission/` | Báo cáo và tài liệu nộp bài |

## 3. Phạm vi thực hiện

- 3 clips: `g01-c1`, `g01-c2`, `g01-c3`.
- Annotation: State và Landmark.
- Kiểm tra chất lượng trước và sau sửa.
- So sánh annotation độc lập trên clip C1.

## 4. Các lệnh chính

```powershell
python -m dms_lab normalize --input exports/before --out work/before
python -m dms_lab check --input work/before --out reports/before

python -m dms_lab normalize --input exports/after --out work/after
python -m dms_lab check --input work/after --out reports/after

python -m dms_lab normalize --input exports/overlap --out work/overlap_r2
python -m dms_lab compare --ref work/after --pred work/overlap_r2 --intersect --out qc/agreement.json
```

## 5. Phân công

| Thành viên | Vai trò | Đóng góp |
|---|---|---|
| Nguyễn Thanh Sơn | Data Engineer, QC, Annotation c1 và c2 | Quản lý dữ liệu và manifest, tổng hợp annotation, chạy normalize/check/compare, tổng hợp QC và viết báo cáo |
| Vũ Đức Toàn | Annotator c3 và c1-r2, Reviewer | Gán nhãn trên CVAT, kiểm tra và sửa annotation, review lỗi và phối hợp đánh giá chất lượng dữ liệu |
## 6. Tài liệu

- `submission/report.md`: Báo cáo tổng kết.
- `STUDENT_LAB.md`: Hướng dẫn thực hiện bài lab.
