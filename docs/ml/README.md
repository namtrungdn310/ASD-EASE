# Chuẩn bị machine learning

**Hiện hành 03/12/2026:** so sánh lại LR/Extra Trees bằng cùng repeated nested GroupCV trên 3.854 cửa sổ. Chọn **Logistic Regression — `shared_lr_all15_wesad_v2`**, ngưỡng lớp 0,76; firmware nguồn 0.5.3. Policy 80/90–65/85 và vòng đời 60s/10s/5,2s/15s giữ nguyên. Xem [kết quả, giới hạn và tích hợp](20-LR-EXTRATREES-SELECTION.md), notebook [15](../../ai/notebooks/15-paired-lr-extratrees-selection.ipynb)/[16](../../ai/notebooks/16-selected-model-refit-export.ipynb). Các mốc Extra Trees bên dưới là lịch sử nghiên cứu, không phải model mặc định mới.

Thực hiện từng bước. Bảng này theo dõi công việc ML hiện tại, không thay bảng phase hoặc kế hoạch nhánh tích hợp.

**Mốc mới nhất 02/12/2026:** theo yêu cầu dùng toàn bộ dữ liệu đang có, đã chạy notebook13 để fit bản cuối Extra Trees32feature/ngưỡng0,44 trên3.854cửa sổ WESAD+REAL+THCS. Export C++ khớp Python trên4.367vector,106test ML đạt; model chưa nạp ESP. Tổng notebook07–13 có139codecell. Xem [bản cuối và bước tích hợp](17-FINAL-ALL-DATA-REFIT.md). Không cần tổ chức đợt thu mới trước bước tích hợp; khi thu bổ sung tự chọn/nhập mã trong khung hiện có, không ép bắt đầu từ REAL_P04. Các bước1–5 dưới đây là lịch sử WESAD; D0–N8 là quy trình nhiều nguồn hiện tại.

| Bước | Nội dung | Trạng thái | Kết quả |
|---|---|---|---|
| 1 | Chốt cấu trúc dữ liệu ML | Hoàn tất đặc tả | [Đầu vào, nhãn và cách lưu](01-ML-DATA-CONTRACT.md) |
| 2 | Kiểm tra WESAD và raw thiết bị hiện có | Hoàn tất kiểm kê | [Báo cáo dữ liệu, đơn vị và phần còn thiếu](02-DATA-AUDIT.md) |
| 3 | Bộ đọc/chuẩn hóa và kiểm tra dataset | Hoàn tất chuyển đổi; HR chưa được chấp nhận cuối cùng | [15 người đã xuất, HR thử nghiệm và giới hạn](03-WESAD-PREPARATION.md) |
| 4 | Đối chiếu HR & phương pháp công bố | Đã xong 4A đối chiếu ECG và 4B đối chiếu MSPTD công bố | [Đối chiếu ECG](04-HR-ECG-REVIEW.md), [Benchmark phương pháp công bố](05-PPG-BENCHMARK.md) |
| 5 | Chốt Feature & Huấn luyện baseline | Hoàn tất huấn luyện LOSO 15 đối tượng | [Tập 36 đặc trưng & Báo cáo baseline (Tuned LR Acc 90.69%, Stress F1 84.66%, 14.285 PPS)](06-BASELINE-MODELS.md) |
| D0 | Tiếp nhận dữ liệu thiết bị nhiều người | Đã kiểm kê 15 mã người, 49 lượt | [Nguồn, nhãn và giới hạn](08-DEVICE-DATA-INTAKE.md) |
| B0 | Tái tạo riêng và chụp bản đối chứng | Đã tạo 715 cửa sổ; chưa train/đo lại phần cứng | [Bộ đồng bộ, lệnh kiểm và bản đối chứng](09-DEVICE-DATA-REBUILD.md) |
| D1 | Bổ sung ghi chú thực nghiệm | Đã xác nhận 12 người THCS, sửa 011 sang stress nhẹ, tách bộ REAL cũ và tái tạo riêng | [Phạm vi đợt, giới tính và chỉnh nhãn](10-FIELD-ANNOTATIONS.md) |
| F3 | Bước 3 quy trình ML mới: đồng nhất đặc trưng Python–ESP | Đã khóa/kiểm công thức production; CSV cũ chưa được coi là gộp train trực tiếp được | [Công thức, parity C++/Python và giới hạn](11-FEATURE-PIPELINE-PARITY.md) |
| F3P | Chuẩn bị feature ứng viên chung trước khi chia tập | Đã tạo 3.854 cửa sổ/32 feature; giữ 14 đoạn ngắn, chưa train hoặc xác nhận chuyển miền GSR | [Dữ liệu, công thức và bước tiếp theo](12-SHARED-FEATURE-DATASET.md) |
| S4 | Chia train/validation/test theo người và phiên | Đã chia 2.441/740/673; kiểm 0 trùng người/phiên/raw giữa tập, giữ THCS12 ở test | [Giao thức, tỷ lệ và giới hạn đánh giá](13-GROUPED-TRAIN-VAL-TEST.md) |
| N5 | Notebook07–10: train/validation/test khóa và hiệu năng | Đã chạy44cell,82test đạt; ứng viên ExtraTrees chưa được chấp nhận thay model ESP | [Kết quả từng nguồn, notebook và quyết định](14-SHARED-MODEL-NOTEBOOKS.md) |
| N6 | Notebook11: chẩn đoán chuyển miền | Đã chạy9cell, replay96.146 dòng khớp; thấy lệch bối cảnh baseline/độ phủ HR, chuẩn bị A/B/C và chọn ngưỡng v2; chưa thay model | [Bằng chứng, giới hạn và đợt thu mới](15-DEVICE-TRANSFER-DIAGNOSIS.md) |
| N7 | Notebook12: ablation A32/B29/C22 | Đã chạy80cell,48cấu hình/24finalist,98test đạt; giữ A32+Extra Trees làm ứng viên phát triển, chưa có kiểm chứng độc lập mới | [Kết quả, giới hạn và bước tiếp theo](16-DEVELOPMENT-FEATURE-ABLATION.md) |
| N8 | Notebook13: fit bản cuối bằng toàn bộ dữ liệu hiện có | Đã fit3.854cửa sổ/32feature, export C++ và kiểm4.367vector;106test đạt, chưa nạp ESP | [Model cuối, phạm vi đánh giá và điểm nối](17-FINAL-ALL-DATA-REFIT.md) |

**Dataset làm việc hiện tại: WESAD**, theo quyết định ngày 2026-11-16. Bắt đầu với stress/không stress, dùng tín hiệu cổ tay. Xem [nguồn, cách tải và đối chiếu thiết bị](../../ai/data/external/wesad/README.md). Không gán các mức nhẹ/vừa/nặng vì WESAD không cung cấp nhãn đó.

EmpathicSchool tạm chờ quyền truy cập, chưa tải hoặc kiểm định file. Chỉ xem xét bổ sung sau khi được cấp quyền và kiểm tra nhãn thực. Xem [trạng thái](../../ai/data/external/empathicschool/README.md).

Đã tải WESAD, đối chiếu checksum nguồn, kiểm tra CRC toàn ZIP, đọc README và kiểm kê `.pkl` của đủ 15 người. Tổng 24,13 giờ bản ghi, khoảng 9,21 giờ nhãn dùng cho bài nhị phân trước lọc/cắt cửa sổ. Đã chuẩn hóa từng kênh, tính độ lớn gia tốc và HR thử nghiệm; chưa có HR được kiểm chứng sai số hoặc model stress.

Raw thiết bị hiện tại chưa ghi tự động đầy đủ: backend đang chạy có 0 raw batch và 0 annotation tại thời điểm kiểm kê bước 2. Trace PPG cũ phục vụ chẩn đoán, chưa phải bộ dữ liệu stress có nhãn.

**Đã hoàn tất đối chiếu HR (Bước 4A & 4B):**
- Bước 4A: Baseline nhân quả đạt MAE gộp 1,76 bpm nhưng độ phủ Stress chỉ 16,40%.
- Bước 4B: Đối chiếu MSPTDfast v2 công bố trên 15 người; ở các cửa sổ chung đạt MAE tương đồng (1,79 vs 1,76 bpm). MSPTD Gated nâng độ phủ Stress lên 61,73% (và Baseline lên 85,58%).
- Đã chỉ ra nguyên nhân sai lệch trong Stress là do nhiễu động cổ tay (ACC tăng mạnh) và hiện tượng nửa nhịp (half-rate do co mạch). Chốt chiến lược feature HR đa tầng (`hr_gated` + `hr_is_valid`) phối hợp với EDA/ACC có độ phủ 100%. Không sửa/nạp firmware ở các bước này.

**Đã hoàn tất Bước 5 (Huấn luyện Baseline & Đánh giá theo người):**
- Đã trích xuất 3.040 cửa sổ 60s trên 15 đối tượng với 36 đặc trưng đa cảm biến (14 EDA, 13 ACC, 9 HR & Validity).
- Đánh giá bằng Leave-One-Subject-Out (LOSO) 15 fold: Logistic Regression đạt Accuracy **89,74%**, Macro F1 **87,95%**, Stress F1 **83,30%**; Random Forest đạt Accuracy **84,08%**, Stress F1 **73,89%**.
- Thực nghiệm cắt bỏ (Ablation study) chứng minh việc bổ sung HR giúp tăng vọt Stress F1 từ 62,97% lên 73,89% (+10,92%).
- Điểm chặn cần xử lý tiếp theo trước khi chạy trên thiết bị thật: hiệu chuẩn hoặc chuẩn hóa chuyển đổi giữa ADC Grove và µS của WESAD. Firmware ESP32 giữ nguyên toàn bộ.
