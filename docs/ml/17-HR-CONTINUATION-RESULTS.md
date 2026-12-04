# Kết quả thử HR duy trì cho AI

Ngày chạy: 03/12/2026. Model đang dùng vẫn là `shared_lr_all15_wesad_v2`.

## Quyết định

**Không đưa trọng số 1×/0,25× vào model hiện tại.** Không ứng viên nào đạt đầy đủ tiêu chí đã đặt trước khi chạy.

Nét vàng vẫn phục vụ hiển thị ngắn hạn; không biến thành HR thật hay nâng phần trăm chất lượng. Không nhân BPM hoặc xác suất với 0,25.

Trọng số 0,25 không có nghĩa HR đó đúng 25%. Với cách B, 12 giá trị giữ từ cùng một HR có tổng trọng số 3, có thể lấn át một quan sát mới trọng số 1. C và D kiểm tra cách giảm tác động đó; cả ba vẫn phải được đối chiếu bằng dữ liệu.

## Cách thử

- 3.854 cửa sổ 60 giây, bước 10 giây; 30 mã người từ WESAD + REAL_P01–P03 + THCS001–012. Giữ 20 nhóm liên kết bảo thủ của nghiên cứu trước.
- 3 lần chia theo người, mỗi lần 5 fold ngoài và 3 fold trong. C, điền thiếu, chuẩn hóa, trọng số train và ngưỡng đánh giá chỉ chọn từ phần train tương ứng.
- Cùng fold, cùng đầu vào ngoài HR trung bình, cùng mặt nạ mất HR cho cả bốn phương án. B–D được train lại riêng để tránh đưa feature mới vào model cũ.
- B: HR thật 1; HR giữ từ quan sát cuối 0,25/giây, tối đa 12 giây. C: 0,25×(1−t/12). D: chia thêm cho 5,5 để tổng trọng số cả chuỗi giữ không quá 0,25.
- Chỉ HR trung bình được dùng thêm giá trị giữ. Độ biến thiên, xu hướng, số và tỷ lệ HR quan sát vẫn từ HR quan sát; không tạo thêm bằng chứng nhịp mới.

## Dữ liệu gốc

| Phương án | Điểm chính¹ | Accuracy | F1 Stress | Recall Stress | Báo nhầm² | Brier ↓ |
|---|---:|---:|---:|---:|---:|---:|
| A — chỉ HR quan sát | 82.44% | 84.39% | 73.51% | 77.71% | 13.02% | 0.1234 |
| B — giữ 0,25 | 82.30% | 84.35% | 73.19% | 76.59% | 12.63% | 0.1233 |
| C — giảm theo tuổi | 82.38% | 84.36% | 73.37% | 77.12% | 12.82% | 0.1236 |
| D — giới hạn tổng đóng góp | 82.42% | 84.43% | 73.53% | 77.52% | 12.88% | 0.1231 |

Trong phép thử này, B giảm recall Stress từ 77,71% xuống 76,59%. C và D gần tương đương A, khoảng tin cậy chênh lệch đều đi qua 0. D tăng Accuracy khoảng 0,04 điểm phần trăm nhưng không tăng điểm chính cân bằng theo người/cohort: chưa đủ lý do thay hệ thống.

¹ Balanced accuracy tính theo người, rồi cân bằng ba cohort. ² Tỷ lệ nhãn No stress bị phân thành Stress tại ngưỡng chỉ được chọn trong train. Các điểm là trung bình ba lần chia.

**Ngưỡng phân loại ở bảng là ngưỡng nghiên cứu chọn trong train, không thay các ngưỡng cảnh báo 80/90/85/65 của Dashboard.** Replay các ngưỡng Dashboard được báo riêng phía dưới.

| So với A | Chênh lệch điểm chính (điểm %) | CI 95% (điểm %) | Toàn bộ tiêu chí |
|---|---:|---:|---|
| B — giữ 0,25 | -0.140 | [-0.277; -0.002] | Không đạt |
| C — giảm theo tuổi | -0.063 | [-0.175; +0.058] | Không đạt |
| D — giới hạn tổng đóng góp | -0.016 | [-0.128; +0.122] | Không đạt |

CI bootstrap ghép cặp 5.000 lần theo nhóm liên kết trong từng cohort; đã lấy trung bình các lần chia trước khi resample. Không coi các cửa sổ chồng nhau là quan sát người độc lập.

Điều kiện chưa đạt: B không tăng điểm chính, cận dưới CI không dương và recall giảm hơn 1 điểm phần trăm; C/D không tăng điểm chính và cận dưới CI không dương. Các điều kiện còn lại đạt trong phép thử này. Đây là tiêu chí lựa chọn offline, không phải siết điều kiện nhận HR khi chạy.

## Khả năng chịu mất HR

Che HR 4/8/12/20 giây mỗi chu kỳ 90 giây, pha cố định theo recording; không dựa vào nhãn. Train trên dữ liệu gốc, đánh giá dữ liệu giữ lại bị che; không retrain theo kết quả kịch bản.

### Mất HR 4 giây

| Phương án | Điểm chính¹ | Accuracy | F1 Stress | Recall Stress | Báo nhầm² | Brier ↓ |
|---|---:|---:|---:|---:|---:|---:|
| A — chỉ HR quan sát | 82.25% | 84.09% | 73.83% | 80.40% | 14.47% | 0.1290 |
| B — giữ 0,25 | 82.35% | 84.25% | 73.78% | 79.38% | 13.86% | 0.1290 |
| C — giảm theo tuổi | 82.28% | 84.16% | 73.76% | 79.65% | 14.09% | 0.1292 |
| D — giới hạn tổng đóng góp | 82.24% | 84.14% | 73.84% | 80.18% | 14.33% | 0.1287 |

### Mất HR 8 giây

| Phương án | Điểm chính¹ | Accuracy | F1 Stress | Recall Stress | Báo nhầm² | Brier ↓ |
|---|---:|---:|---:|---:|---:|---:|
| A — chỉ HR quan sát | 82.40% | 83.36% | 73.41% | 82.28% | 16.22% | 0.1382 |
| B — giữ 0,25 | 82.42% | 83.70% | 73.64% | 81.54% | 15.47% | 0.1381 |
| C — giảm theo tuổi | 82.41% | 83.57% | 73.55% | 81.79% | 15.74% | 0.1383 |
| D — giới hạn tổng đóng góp | 82.42% | 83.45% | 73.51% | 82.22% | 16.07% | 0.1380 |

### Mất HR 12 giây

| Phương án | Điểm chính¹ | Accuracy | F1 Stress | Recall Stress | Báo nhầm² | Brier ↓ |
|---|---:|---:|---:|---:|---:|---:|
| A — chỉ HR quan sát | 81.81% | 82.57% | 73.02% | 84.35% | 18.12% | 0.1489 |
| B — giữ 0,25 | 81.99% | 83.05% | 73.34% | 83.46% | 17.11% | 0.1488 |
| C — giảm theo tuổi | 81.96% | 82.99% | 73.37% | 83.86% | 17.35% | 0.1490 |
| D — giới hạn tổng đóng góp | 81.88% | 82.80% | 73.27% | 84.38% | 17.82% | 0.1487 |

### Mất HR 20 giây

| Phương án | Điểm chính¹ | Accuracy | F1 Stress | Recall Stress | Báo nhầm² | Brier ↓ |
|---|---:|---:|---:|---:|---:|---:|
| A — chỉ HR quan sát | 81.09% | 80.05% | 71.07% | 87.32% | 22.78% | 0.1785 |
| B — giữ 0,25 | 81.10% | 80.70% | 71.50% | 86.43% | 21.53% | 0.1782 |
| C — giảm theo tuổi | 81.16% | 80.58% | 71.48% | 86.86% | 21.85% | 0.1784 |
| D — giới hạn tổng đóng góp | 81.17% | 80.38% | 71.36% | 87.23% | 22.27% | 0.1783 |

## Từng nguồn và cảnh báo

| Phương án | WESAD BA/người | REAL P01–03 BA/người | THCS BA/người | HIGH trên nhãn No stress³ |
|---|---:|---:|---:|---:|
| A — chỉ HR quan sát | 85.19% | 80.43% | 81.69% | 6.57% |
| B — giữ 0,25 | 84.83% | 80.38% | 81.69% | 6.51% |
| C — giảm theo tuổi | 85.06% | 80.38% | 81.69% | 6.75% |
| D — giới hạn tổng đóng góp | 85.17% | 80.41% | 81.69% | 6.56% |

³ Replay hysteresis 80/90/85/65 trên các cửa sổ theo thời gian. Đây không phải nhãn mức độ stress, không chứng minh đã gửi cảnh báo điện thoại và không tái hiện contact/grace 1 Hz.

## Kiểm tra triển khai

- Python ↔ C++: PASS, 312 đối chiếu cửa sổ, sai số cho phép 1e-10.
- Prototype C++ thêm 1488 byte trạng thái cho một biến thể; không cấp phát theo chiều dài recording.
- Thời gian đo dưới đây trên máy Windows, không phải ESP32. Gồm cập nhật mỗi giây và trích xuất 32 feature mỗi 10 giây; p95 có tính lần trích xuất. Độ phân giải và nhiễu host không đủ kết luận ứng viên nhanh hơn từ các số gần nhau; thời gian lớn nhất không phải bảo đảm thời gian xấu nhất trên ESP.

| Phương án | p50 (µs) | p95 (µs) | Lớn nhất (µs) |
|---|---:|---:|---:|
| A — chỉ HR quan sát | 0.100 | 1.600 | 11.100 |
| B — giữ 0,25 | 0.100 | 1.600 | 2.200 |
| C — giảm theo tuổi | 0.100 | 1.600 | 1.700 |
| D — giới hạn tổng đóng góp | 0.100 | 1.600 | 1.700 |

## Giới hạn và bước tiếp

- Dữ liệu này đã từng dùng nghiên cứu/refit; đây là đánh giá lại theo nhóm, không phải một test độc lập mới. THCS chỉ có 40 cửa sổ, trong đó một cửa sổ Stress: chưa đủ kết luận về khả năng phát hiện Stress tại trường.
- Dữ liệu cũ chỉ có HR theo giây, không có đầy đủ mã/tuổi từng nhịp thật. Mỗi HR hợp lệ trong phép thử là một quan sát 1 Hz, không khẳng định là một nhịp độc lập. Giá trị giữ là HR cuối, không tái tạo chính xác ngoại suy nét vàng trên FE.
- Dữ liệu THCS chỉ tạo hai nhóm liên kết khi giữ quan hệ recording/session của nghiên cứu trước; CI không mô tả đầy đủ biến thiên giữa 12 người THCS độc lập. Không tách lại các nhóm chỉ để tăng điểm.
- Không dùng bảng này để suy ra sai số BPM. Không đủ dữ liệu chất lượng nhịp để xác định trọng số 0,25 là xác suất đúng hoặc chuẩn kỹ thuật.
- Giữ pipeline AI hiện hành: HR quan sát và xử lý thiếu của model; giữ thời gian hiệu chuẩn 60 giây, cập nhật 10 giây, grace 5 giây và các ngưỡng cảnh báo đã chốt. Không chỉnh RR/Kalman/LED, không siết cổng HR.
- Nếu thử tiếp trong tương lai: trước tiên ghi rõ tuổi/nguồn của từng HR tại firmware, rồi đối chiếu feature và xác suất trên cùng timeline; chỉ thử trọng số thích nghi khi có bằng chứng. Không cần thu thêm cho việc kết luận phép thử này.

Hash model/feature/dữ liệu nguồn giữ nguyên: **True**. Production changed: **False**. Không nạp firmware thử nghiệm.

## Tái hiện

Mở [notebook 17](../../ai/notebooks/17-hr-continuation-comparison.ipynb) bằng kernel `.venv`. Output từng cell đã lưu. Kết quả JSON/NPZ nằm local tại `ai/models/shared-stress-study-hr-continuation-v2/`, không đưa dữ liệu cá nhân vào Git.

Kiểm tra riêng: `cd ai` rồi `..\.venv\Scripts\python.exe -m pytest -q tests/test_hr_continuation.py`.
