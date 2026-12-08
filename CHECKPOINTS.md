# Checkpoint Day 21 · DMS

Các mốc tính từ lúc nhóm bắt đầu thực hành, sau buổi demo. Mỗi thành viên cài CVAT cục bộ và chuẩn bị công cụ [trước buổi](STUDENT_LAB.md#2-bạn-nhận-được-gì).

| Mốc | Làm gì | Cần hiểu | Sản phẩm và cách tự kiểm |
|---|---|---|---|
| 0:00–0:15 | Chạy `prepare`, `preflight --cvat on` và thử E1–E4 trên task của mình. | Mỗi annotator dùng CVAT của mình. Task gốc và bản gán độc lập có tên khác nhau. | `0 FAIL`, `[PASS] CVAT auth`. Dry-run liệt kê 2 task cho mỗi người gán. |
| 0:15–1:15 | A/B/C gán c1/c2/c3. Người thứ tư gán riêng c1 và 3 ảnh tổng hợp của c1. | Giữ một track cho tài xế, cùng group cho 7 cụm landmark. Dùng `unknown` khi thiếu bằng chứng và ghi lý do. | Đã Save nhãn trên CVAT. Người gán c1 độc lập có hai task đuôi `-r2`. |
| 1:15–1:35 | Xuất annotations-only, gom 6 ZIP, chạy `normalize` và `check`. | Flag cho biết mục cần xem lại. Các ZIP phải thuộc đúng clip và đúng lượt. | `reports/before/` có CSV, JSON và HTML. Bản gộp đủ 3 clip, 12 ảnh và không thiếu export. |
| 1:35–2:15 | Xem flag trên CVAT, ghi quyết định, sửa và xuất lại. | Đối chiếu bằng clip/frame và bằng chứng. Sửa nhãn ở CVAT để có thể chạy lại từ export. | Có ít nhất 3 dòng review đủ quyết định và bằng chứng. Chạy lại từ 6 ZIP trong `exports/after/` để có `reports/after/`. |
| 2:15–2:35 | Gom 2 ZIP overlap, đo `compare --intersect`, phân xử và điền phiếu QC. | Đồng thuận đo mức giống nhau giữa hai người gán. Quyết định QC dùng mẫu số riêng cho từng tầng. | `qc/agreement.json` chỉ đo c1 và các ảnh chung. Phiếu QC và tóm tắt trước/sau có quyết định và lý do. |
| 2:35–3:00 | Viết báo cáo, gom `submission/`, commit, push và gắn tag. | Coach chấm commit mà tag `day21-submission` trỏ tới lúc chốt bài. | Kiểm tag trên fork public và nộp link qua LMS theo [SUBMISSION.md](SUBMISSION.md). |

Các lệnh xuất và kiểm lại nằm trong [quy trình thực hành](STUDENT_LAB.md#5-quy-trình-bắt-buộc).
