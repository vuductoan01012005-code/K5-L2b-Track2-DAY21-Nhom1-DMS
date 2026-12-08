
# Báo cáo Day 21 · DMS — Nhóm 01

**Project:** Driver Monitoring System (DMS)  
**Group:** G01  
**Repository:** K5-L2b-Track2-DAY21-Nhom1-DMS  
**Version:** `68483fe04394`

## 1. Phạm vi dữ liệu

Nhóm thực hiện bài lab Driver Monitoring System (DMS) trên ba clip:

- `g01-c1`
- `g01-c2`
- `g01-c3`

Dữ liệu được chia thành hai nhóm annotation:

- **State:** trạng thái và hành vi của tài xế theo từng frame.
- **Landmark:** các điểm đặc trưng trên khuôn mặt.

Nhóm triển khai annotation trên CVAT, export dữ liệu, chuẩn hóa bằng công cụ `dms_lab`, kiểm tra chất lượng và thực hiện đối chiếu annotation độc lập trên clip C1.

Tập overlap được sử dụng để so sánh gồm:
- 480 frame state của clip C1.
- 150 điểm landmark.
- Dữ liệu event tương ứng với clip C1.

## 2. Ca khó và cách xử lý

| Ca khó | Vấn đề | Hướng xử lý |
|---|---|---|
| Mắt trái/phải không đồng nhất | Một mắt nhắm, mắt còn lại mở | Đánh giá trạng thái từng mắt riêng biệt |
| Mắt nhắm kéo dài | Event có thể chạm biên clip | Kiểm tra thời lượng và trạng thái event |
| Miệng mở rộng kéo dài | Khó phân biệt trạng thái mouth và event ngáp | Đối chiếu guideline về mouth và yawn |
| Landmark bị che khuất | Không xác định được tọa độ chính xác | Sử dụng visibility phù hợp |
| Face và skeleton không cùng group | Công cụ phát hiện BAD_GROUP | Kiểm tra group_id giữa face và skeleton |
| Event không khớp state | Event và trạng thái mắt có thể mâu thuẫn | Đối chiếu timeline giữa state và event |

## 3. Số liệu trước / sau

### 3.1. Kết quả kiểm tra trước sửa

Kết quả `dms_lab check` ban đầu:

| Chỉ số | Số lượng |
|---|---:|
| Total flags | 14 |
| Blocker | 0 |
| Error | 13 |
| Review | 1 |

Chi tiết các loại flag:

| Loại flag | Số lượng |
|---|---:|
| BAD_GROUP | 8 |
| EVENT_DURATION | 2 |
| EVENT_STATE_CONFLICT | 3 |
| REVIEW_FLAG | 1 |

Các flag trên là kết quả kiểm tra tự động, chưa mặc định là lỗi đã được reviewer xác nhận.

### 3.2. Kết quả sau sửa

| Chỉ số | Trước sửa | Sau sửa |
|---|---:|---:|
| Total flags | 14 | Chưa xác nhận |
| Blocker | 0 | Chưa xác nhận |
| Error | 13 | Chưa xác nhận |
| Review | 1 | Chưa xác nhận |

Báo cáo sau sửa được lưu tại:

- `reports/after/report.html`
- `reports/after/issues.csv`

Cần đối chiếu kết quả sau sửa để xác nhận các lỗi đã được xử lý.

## 4. Đồng thuận và phân xử (IAA)

Nhóm sử dụng annotation độc lập replica 2 trên clip C1 để đánh giá mức độ đồng thuận giữa hai annotator.

Lệnh thực hiện:

```powershell
python -m dms_lab compare --ref work/after --pred work/overlap --intersect --out qc/agreement.json
```

### 4.1. Kết quả so sánh

| Hạng mục | Kết quả |
|---|---:|
| Landmark expected | 150 |
| Landmark errors | 44 |
| Landmark NME | 0.01222232867059397 |
| State frames | 0 |
| Event TP | 0 |
| Event FP | 0 |
| Event FN | 0 |
| Event F1 | Không xác định |

### 4.2. Nhận xét

- **Landmark:** Có 150 điểm được đưa vào đối chiếu, công cụ ghi nhận 44 điểm sai khác.
- **NME:** Đạt khoảng 0.01222, tương đương 1.22%.
- **State:** Chưa có frame chung để tính frame error rate.
- **Event:** Không có TP, FP, FN nên chưa thể tính F1.

Kết quả cần được kiểm tra lại đường dẫn reference và prediction trước khi chốt IAA chính thức.

## 5. Quyết định QC

Nhóm sử dụng các tài liệu sau để tổng hợp chất lượng:

| File | Nội dung |
|---|---|
| `qc/review_log.csv` | Nhật ký review các flag |
| `qc/qc_form.csv` | Phiếu kiểm tra QC |
| `qc/qc_input_before.yaml` | Số liệu QC trước sửa |
| `qc/qc_input_after.yaml` | Số liệu QC sau sửa |
| `qc/qc_summary.json` | Kết quả tổng hợp QC |

Mỗi flag cần được reviewer đánh giá dựa trên annotation thực tế và bằng chứng cụ thể.

Các trạng thái review:

- `confirmed`: lỗi được xác nhận nhưng chưa sửa.
- `fixed`: lỗi được xác nhận và đã sửa.
- `false_positive`: flag không phải lỗi thực tế.
- `unresolved`: chưa đủ bằng chứng để kết luận.

### 5.1. Quy tắc quyết định

| Điều kiện | Quyết định |
|---|---|
| Thiếu quyền, reference hoặc guideline | Hold |
| Còn lỗi nghiêm trọng chưa phân xử | Hold |
| Lỗi hệ thống hoặc một layer có tỷ lệ lỗi > 10% | Rework toàn bộ |
| Một layer có tỷ lệ lỗi > 5% đến 10% | Rework một phần |
| Mọi layer có tỷ lệ lỗi ≤ 5%, review hoàn tất | Release |

**Trạng thái hiện tại:** Chưa chốt quyết định QC cuối cùng do cần hoàn thiện review log, phiếu QC và xác nhận kết quả sau sửa.

## 6. Hạn chế

- Tập overlap hiện mới được thực hiện trên clip C1, chưa đại diện cho toàn bộ ba clip.
- State agreement chưa có frame chung nên chưa thể tính mức độ đồng thuận.
- Event agreement chưa có dữ liệu đủ điều kiện để tính F1.
- Kết quả landmark có sai khác cần reviewer đối chiếu trực tiếp trên CVAT.
- Các flag tự động cần được phân loại bằng review thủ công trước khi đưa vào thống kê lỗi xác nhận.
- Báo cáo QC cuối cùng phụ thuộc vào việc hoàn thiện review log, phiếu QC và hai bộ số liệu before/after.

---

**Trạng thái báo cáo:** Bản tổng hợp tiến độ, chưa phải kết quả QC cuối cùng.
