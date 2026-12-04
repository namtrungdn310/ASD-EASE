# Lý do cảnh báo từ mô hình

Từ firmware nguồn `0.5.5-shared32-explain`, LR hiện hành gửi thêm `inference.explanation` trong telemetry 1.3. Trường này tùy chọn: backend/frontend vẫn nhận firmware cũ không có giải thích. Cần nạp firmware mới để lượt đo mới có dữ liệu này.

## Phép tính

Với đúng 32 đặc trưng đã dùng để dự đoán, firmware tính các hạng `coefficient × standardized_input`, bao gồm bộ điền thiếu và các cờ thiếu của model đã xuất. Tổng các hạng cộng hệ số chặn bằng logit; sigmoid của tổng phải khớp `raw_probability`. Đây là phép tách tuyến tính theo [hệ số và hệ số chặn của Logistic Regression](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.LogisticRegression.html), không phải SHAP, phần trăm đóng góp hoặc kết luận nguyên nhân sinh lý.

Không đổi predictor, trọng số, tham số lọc HR, cửa sổ 60 giây, bước 10 giây, hiệu chuẩn, grace hay policy 80/90–65/85. Chỉ tính giải thích khi có một inference mới; giữ cùng kết quả trong các gói lặp. Reset xóa giải thích cũ. Forest rollback không có phương pháp tuyến tính này nên không gửi trường giải thích.

## Gói dữ liệu

`explanation` gồm `version=1`, `method="lr-logit-v1"` và năm số hữu hạn:

| Trường | Nội dung |
| --- | --- |
| `bias` | Hệ số chặn của model |
| `hr` | Các đặc trưng HR quan sát được, chỉ số 25–31 |
| `gsr` | Các đặc trưng điện da quan sát được, chỉ số 0–12 |
| `motion` | Các đặc trưng gia tốc quan sát được, chỉ số 14–22 |
| `availability` | Độ phủ 13/23/24, hạng điền thiếu và các cờ thiếu |

Đặc trưng thiếu được đưa vào `availability`, không gán ảnh hưởng của giá trị điền bù cho số đo HR/GSR thật. Mốc so sánh là giá trị 0 sau chuẩn hóa theo tập train; không phải nhịp tim nghỉ cá nhân. Mỗi hạng nằm trong ±1.000.000; xác suất tái tạo được phép lệch tối đa 0,0001 do serialize số và float. Sai định dạng hoặc không khớp xác suất bị từ chối ở bộ nhận.

## Hiển thị và lịch sử

Cột Lý do chọn tối đa hai nhóm có đóng góp dương lớn nhất, nhóm thứ hai phải đạt ít nhất 20% nhóm đầu. Ví dụ: “Đóng góp tăng điểm: nhóm nhịp tim và nhóm gia tốc.” Hạng âm không bị diễn giải là tăng căng thẳng. Tình trạng dữ liệu vẫn có thể là yếu tố đóng góp chính nếu model thật sự dùng nó.

Xác suất ở danh sách vẫn là cực đại của đợt theo hợp đồng hiện có. Lý do lấy từ đúng snapshot đạt cực đại này; nếu hòa thì chọn gói mới nhất. Khi có giải thích, API trả thêm `reason_event_id` và `reason_timestamp_ms` để biểu đồ chi tiết mở đúng cửa sổ đó. Không ghép xác suất cực đại với lý do của một lần dự đoán thấp hơn về sau. Chỉ mục cũ được bổ sung mốc cực đại trên từng trang cần đọc; không quét lại toàn bộ lịch sử mỗi lần tải.

`PARTIAL_EVIDENCE` và `MULTISENSOR_EVIDENCE` chỉ mô tả tình trạng dữ liệu nên không còn được dùng làm lý do cảnh báo. Bản ghi cũ không lưu đóng góp sẽ hiện “Chưa lưu lý do cảnh báo”; không thể lấy biểu đồ 1 Hz để khẳng định tái hiện đúng vector đầu vào cũ. Không sửa các snapshot lịch sử.

## Kiểm tra

- `scripts/check_shared_runtime.py`: 500 vector có/không thiếu, tổng đóng góp khớp predictor, giữ nguyên kết quả; cả lifecycle hiện hành và forest rollback.
- `scripts/check_measurement_quality.py`: serializer C++ thật qua schema backend, ví dụ gói trong `lifecycle_v3_selected_example.json`.
- `backend/tests/test_inference_explanation.py`, `test_ai_reports.py`: kiểm tra tính nhất quán, lý do theo snapshot, giữ nguyên lịch sử và xác suất.
- `frontend/tests/shared-lifecycle.test.mjs`, `ai-reports.test.mjs`: nhận gói cũ/mới, giữ logic lifecycle và hiển thị lý do.

Các bài native không thay nghiệm thu sau khi nạp board.
