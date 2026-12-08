# Quy tắc Day 21 · DMS

## Làm theo nhóm

- Chia vai theo [hướng dẫn](STUDENT_LAB.md#3-phân-vai-luân-phiên-được-ghi-rõ-trong-readme). Ghi rõ ai gán clip nào, ai review và ai gom bài. Người gán overlap giữ bản của mình độc lập cho đến khi đo đồng thuận.
- Dùng đúng gói và mã clip của nhóm. Dùng cùng guideline và giữ tên task khi chia sẻ các bản xuất.
- Có thể dùng công cụ hỗ trợ lập trình. Nhóm chịu trách nhiệm về nhãn, số liệu, quyết định QC và phần giải thích khi được hỏi.

## Dữ liệu và tài khoản

- Dùng ảnh LaPa trong phạm vi bài lab theo `data/ATTRIBUTION.md`. Giữ gói đề, ảnh, video và token CVAT trên máy. Chia sẻ ZIP annotations-only qua kênh riêng của nhóm.
- Fork bài nộp là public. Kiểm nội dung trước khi commit, gồm cả bên trong ZIP. Xem [danh sách tệp cần nộp](SUBMISSION.md#tệp-cần-nộp).

## Gán nhãn và kiểm tra

- Dùng [guideline v1.1](STUDENT_LAB.md#4-guideline-nhãn-schema-lab-v11). Nếu khuất hoặc thiếu bằng chứng, dùng trạng thái và lý do phù hợp. Tự gán ảnh LaPa theo mặt được chỉ định trong gói nhóm.
- Giữ bản xuất trước khi sửa. Sửa lỗi đã xác nhận trên CVAT, lưu và xuất lại vào thư mục mới. Sinh `normalized/` và báo cáo từ bản xuất đó.
- Ghi bằng chứng cho từng flag đã xem và số liệu làm căn cứ cho quyết định Release, Hold hoặc Rework. Tra [rubric](STUDENT_LAB.md#7-rubric-100-điểm--bonus-tối-đa-20) để biết cách tính điểm.
