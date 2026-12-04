# Thử bổ sung xu hướng gần đây vào model 60 giây

Ngày chạy: 05/12/2026. **Đã triển khai và chạy bộ thử; chưa thay model trên ESP.** Quyết định phần mềm: `DO_NOT_PROMOTE`.

## Nội dung đã làm

Một model Logistic Regression có 50 đầu vào: giữ nguyên 32 feature gốc, thêm 18 feature từ 10/20 giây cuối của cùng cửa sổ 60 giây. Các feature mới gồm chênh lệch HR/GSR so với phần trước của cửa sổ, xu hướng HR/GSR, chênh lệch độ lớn/độ biến động gia tốc và tỷ lệ có quan sát.

Giữ bước 10 giây, ngưỡng 80/90–65/85 và thuật toán HR hiện tại. Không tạo dữ liệu HR, không ép xác suất, không đổi nhãn. Đây không phải model phụ 20 giây tự hạ trạng thái.

Notebook [19-recent-trends-60s-model.ipynb](../../ai/notebooks/19-recent-trends-60s-model.ipynb) có đầy đủ output sáu code cell đã chạy.

## Cách kiểm tra

- 3.854 cửa sổ từ bộ dữ liệu đã chốt. 32 feature gốc tái tạo khớp dữ liệu chuẩn trong sai số số học 1e-10.
- Bảo toàn quy tắc HR công bố của WESAD tại ranh giới nhãn: không đưa phần hỗ trợ HR của đoạn trước vào đoạn sau. Các feature mới không dùng dữ liệu tương lai hoặc qua nhãn khác.
- Ba lần chia, mỗi lần năm outer fold; cùng train/held-out theo người như baseline đã khóa. Kiểm cả nhóm người, quyền sở hữu và khoảng thời gian không chồng lấn giữa hai tập.
- Trong train của mỗi outer fold, chạy ba inner fold để chọn C từ 0,03 / 0,3 / 3 / 10 và ngưỡng lớp nghiên cứu. Tiền xử lý và trọng số chỉ fit trên train của fold.
- Điểm baseline dùng dự đoán ngoài tập huấn luyện đã khóa. Không chấm model refit toàn bộ trên dữ liệu nó đã học.
- Các ngưỡng ứng dụng 80%/90% không được chọn lại theo kết quả held-out.

Đây là nghiên cứu hồi cứu trên dữ liệu đã được phân tích, không phải đánh giá độc lập mới.

## Kết quả chính

| Lần chia | Balanced accuracy theo người/nguồn: gốc → 50 feature | Cửa sổ không stress trên thiết bị có xác suất ≥99%: gốc → mới |
|---|---:|---:|
| 20261203 | 80,84% → 80,95% | 71 → 74 |
| 20261204 | 82,57% → 81,71% | 77 → 85 |
| 20261205 | 83,91% → 86,78% | 78 → 90 |

Điểm phân loại có lúc tăng, nhưng mục tiêu giảm xác suất gần 100% **không đạt**: số cửa sổ không stress có xác suất ≥99% tăng trong cả ba lần chia. Các cửa sổ chồng lấn, ba lần chia dùng lại cùng dữ liệu; không coi các số này là ba nhóm người độc lập.

## Khả năng lên mức

Khả năng vượt 80%/90% không được bảo toàn đồng đều:

- Ở lần chia 20261205, trên 150 cửa sổ stress REAL_P01–P03, tỷ lệ vượt 80% giảm từ 94,67% xuống 86,00%; tỷ lệ vượt 90% giảm từ 92,67% xuống 85,33%.
- Lần chia 20261204 giữ được lần đầu vượt 80% trong giới hạn chậm tối đa một bước 10 giây ở 32/35 đoạn mà baseline từng vượt. Lần chia 20261205 đạt 36/37 đoạn ở mốc 80%, và 34/35 đoạn ở mốc 90%.
- Trên THCS chỉ có một cửa sổ mang nhãn stress, không đủ để đánh giá khả năng lên mức hoặc phục hồi riêng của nhóm này.

Đây là mốc vượt ngưỡng trong các đoạn đã gán nhãn, không phải thời điểm bắt đầu căng thẳng hay hồi phục sinh lý được đo độc lập.

## Quyết định và bàn giao

**Giữ nguyên model đang chạy.** Bản 50 feature chưa đáp ứng đồng thời hai yêu cầu: giảm hiện tượng gần 100% và bảo toàn đường lên mức. Không export hoặc nạp một bản có điểm phân loại trung bình cao hơn nhưng không đạt mục tiêu vận hành.

Không chỉnh ngưỡng sàng lọc sau khi xem điểm để đổi kết quả thành đạt. Quy tắc đặt trước tại [recent_trends_study_v1.json](../../ai/contracts/recent_trends_study_v1.json); một vài giới hạn số học là tiêu chí cho phép thử này, không phải tiêu chuẩn chung.

Mã có thể tái hiện: [recent_trends.py](../../ai/src/feature_extraction/recent_trends.py), [recent_trends_study.py](../../ai/src/models/recent_trends_study.py). Kết quả local: `ai/models/shared-stress-study-recent50-v1/results.json`; cache và các checkpoint được Git bỏ qua.

Model chính, header firmware, HR, vòng đời đo, ngưỡng và dữ liệu nguồn đã đối chiếu hash và giữ nguyên. Chưa tuyên bố parity C++ hoặc hiệu năng ESP cho bản 50 feature vì bản này không qua bước lựa chọn phần mềm.
