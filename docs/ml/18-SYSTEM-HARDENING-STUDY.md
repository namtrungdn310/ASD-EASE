# Kiểm shared32 và so sánh model

Ngày03/12/2026. Notebook14 chạy tuần tự từng cell và lưu output. Notebook07–13, raw gốc, dữ liệu chú giải và final refit không thay.

## Bản model giữ lại

`shared_stress_all15_wesad_refit_v1`: Extra Trees64 cây, depth5, min leaf10, threshold0,44. Header đóng gói từ artifact đã khóa;32 feature → imputer +7 cờ thiếu →39 đầu vào nội bộ. Không làm tròn threshold/weight để giảm kích thước.

Model hash: `41ac57b18d37b5c2fbc7015604650b34167f8da2b530e5e13f26fea47d87cb90`.

Port đầy đủ: bin median1 giây đã hoàn tất, GSR `abs(log(raw/baseline))` với5 bin dương đầu, ACC/HR missing-preserving, window60s/step10s. Không dùng HR75 mặc định hoặc rule HRV/quiet-hand của model36 để sửa xác suất forest. Ngưỡng hiển thị/cảnh báo0,8/0,9 là policy kỹ thuật, chưa phải mức độ stress được học và xác nhận từ nhãn nhiều mức.

## Kết quả kiểm số học

- 12 stream tổng hợp: missing, gap, median, reset; Python/C++ đúng tolerance.
- Dữ liệu snapshot hiện có:25 nhóm,815 cửa sổ;0 quyết định lớp khác nhau. Max absolute error feature1,14e-13, probability8,88e-16.
- Wrapper C++: warmup60s, stride10s; thiếuHR vẫn sử dụng GSR/IMU, hoàn toàn không có dữ liệu thì UNCERTAIN. Reset không tạo inference mới giả.
- Đây là parity triển khai, không phải điểm accuracy trên người mới. Host timing không thay timing ESP.

## Nghiên cứu bổ sung

Nguồn WESAD + REAL_P01–P03 + THCS001–012,3854 window,20 nhóm liên thông bảo thủ theo người/phiên. Nested3 outer ×3 inner GroupCV; imputer/scaler/weights học trong train mỗi fold. Threshold chọn bằng inner OOF trước khi xem outer fold. Thử6 cấu hình định trước: Logistic Regression C0,3/3/10 và Extra Trees32/64/96 cây với giới hạn depth/leaf.

Run v1 có cột Brier tổng hợp dùng hard decision thay probability; đã giữ lại kết quả cũ local và chạy lại run v2 với probability OOF đúng. Notebook14 hiện hiển thị v2; không dùng số Brier v1. Có test độc lập kiểm nhóm không giao nhau và Brier không bị thay bằng accuracy.

| Candidate | Accuracy OOF | F1 stress |
|---|---:|---:|
| Logistic C10 |85,24%|76,38%|
| Logistic C3 |84,48%|75,75%|
| Logistic C0,3 |84,48%|75,33%|
| Extra64/depth5/leaf10 |80,90%|70,51%|
| Extra96/depth7/leaf5 |79,68%|69,09%|
| Extra32/depth4/leaf8 |77,11%|66,62%|

Đây là nghiên cứu hồi cứu trên dữ liệu đã được xem trước, **không phải test độc lập mới**, không so trực tiếp với điểm của protocol cũ. Logistic C10 tốt hơn về điểm gộp nhưng các candidate đều bỏ sót window stress THCS duy nhất trong lượt đánh giá này. Không đổi nhãn hoặc dùng số đông WESAD che hạn chế đó. Chưa đủ bằng chứng đổi artifact đã khóa hoặc hứa độ chính xác tốt nhất trên người khác.

Output đầy đủ theo cohort/người, false-positive rate, Brier và host latency nằm ở `ai/models/system-hardening-study-v2/` local. Không đưa raw/người thật vào CI. Việc tích hợp shared32 không chờ thu thêm dữ liệu.

## Chọn profile

- Sau kiểm parity toàn pipeline và chạy trên ESP thật ngày03/12/2026, profile mặc định `esp32s3_supermini` chọn shared32. `npm run device:flash` dùng profile này; `npm run dev` vẫn không tự nạp.
- `esp32s3_shared_check`: build kiểm CI, không dùng credential thật để kết nối.
- `esp32s3_shared`: bản để nghiệm thu/nạp riêng shared32 với credential local, cùng RR và pin hiện có.
- `esp32s3_legacy_model` giữ nhánh hybrid36 để rollback có chủ đích; không chạy song song hoặc tự chọn theo xác suất.
- Đã nhận frame DEVICE, inference bước10s và reset ACK APPLIED trên board. Đây là kiểm tích hợp/tốc độ, **không phải nghiệm thu accuracy người mới**. Số đo và kiểm còn thiếu nằm trong [nhật ký hardening](../SYSTEM_HARDENING_EXECUTION.md).
