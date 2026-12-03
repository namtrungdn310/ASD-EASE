# Chọn Logistic Regression thay Extra Trees

Ngày 03/12/2026. Quyết định: dùng **Logistic Regression**, phiên bản `shared_lr_all15_wesad_v2`, làm model shared32 mặc định. Đây là kết quả so sánh lại bằng cùng một giao thức, không chọn theo accuracy trên dữ liệu vừa dùng để train.

## Dữ liệu và cách so sánh

- Giữ toàn bộ 3.854 cửa sổ: WESAD 3.107, REAL_P01–P03 707, THCS001–012 40; không thêm dữ liệu giả để chấm điểm.
- Tổng 30 mã người, nhưng chỉ có 20 nhóm độc lập bảo thủ theo quan hệ người/phiên. Riêng THCS có 12 mã người nhưng còn liên kết phiên nên giữ thành hai nhóm, không chia nhỏ để tăng điểm.
- Hai model dùng cùng 32 feature, cùng các fold và trọng số huấn luyện. Bảy cờ thiếu dữ liệu tạo thành 39 đầu vào nội bộ. Median, scaler và trọng số chỉ học từ phần train tương ứng.
- Chạy ba lượt nested GroupCV: mỗi lượt 5 fold ngoài, 3 fold trong. Fold trong chọn cấu hình và ngưỡng; fold ngoài chấm dữ liệu chưa dùng để fit/chọn cấu hình trong lượt đó. Kiểm cả trùng người, phiên, đoạn và khoảng raw chồng nhau.
- Mỗi họ có bốn cấu hình ứng viên. Tiêu chí chính đã khóa trước: balanced accuracy trung bình theo người, cân bằng ba nguồn. Chênh lệch dưới một điểm phần trăm mới ưu tiên model nhẹ hơn.
- Giữ xác suất thô. Không kéo xác suất về 80%/90% để làm đẹp Dashboard.

Giao thức được commit trước khi chạy tại [kế hoạch 19](19-LR-EXTRATREES-COMPARISON-PLAN.md) và [contract](../../ai/contracts/shared_model_selection_v2.json). Cách chia dựa trên [grouped CV](https://scikit-learn.org/stable/modules/cross_validation.html#cross-validation-iterators-for-grouped-data) và [nested CV](https://scikit-learn.org/stable/auto_examples/model_selection/plot_nested_cross_validation_iris.html). Đọc từng output trong [notebook 15](../../ai/notebooks/15-paired-lr-extratrees-selection.ipynb); fit/export và chi phí ở [notebook 16](../../ai/notebooks/16-selected-model-refit-export.ipynb).

Đây vẫn là **so sánh hồi cứu** trên dữ liệu đã được nghiên cứu ở những đợt trước. Không gọi là tập test độc lập mới hoặc bằng chứng độ chính xác trên người chưa từng gặp. Notebook 07–14, nhãn, raw và artifact cũ được giữ nguyên.

## Kết quả

Trung bình ba lượt đánh giá ngoài; phần trăm bên dưới không phải accuracy sau fit toàn bộ:

| Chỉ số | Logistic Regression | Extra Trees |
|---|---:|---:|
| Balanced accuracy theo người/nguồn — tiêu chí chính | **82,44%** | 75,72% |
| Accuracy gộp cửa sổ | **84,39%** | 80,93% |
| F1 lớp stress | **73,51%** | 65,45% |
| Recall stress | **77,71%** | 64,53% |
| Báo nhầm trên cửa sổ không stress | 13,02% | **12,70%** |
| Brier, thấp hơn tốt hơn | **0,1234** | 0,1518 |

Logistic Regression hơn 6,72 điểm phần trăm ở tiêu chí chính. Bootstrap ghép cặp theo nhóm, lấy mẫu trong từng nguồn, cho khoảng chênh lệch 95% khoảng +2,01 đến +9,02 điểm. Khoảng này phụ thuộc những nhóm hiện có; không thay việc kiểm định ngoài thực tế.

**Không thắng mọi mặt:** riêng REAL, LR bắt stress 77,11% so với 56,00% của Extra Trees, nhưng báo nhầm tăng từ 17,65% lên 36,33%; accuracy REAL giảm từ 76,76% xuống 66,53%. THCS chỉ có **một** cửa sổ stress và cả hai model đều bỏ sót nó. Vì vậy không dùng accuracy gộp để tuyên bố hệ thống đã nhận đúng stress ở học sinh ASD, hoặc đã học được ba mức stress lâm sàng.

Policy ứng dụng cũng được replay riêng, giữ nguyên các ngưỡng đã chốt. Tiêu chí theo người/nguồn của replay LR khoảng 84,39%, Extra Trees khoảng 76,22%. Đây chỉ là replay các cửa sổ; thiếu lịch sử tiếp xúc 1 Hz để chứng minh báo điện thoại trên người thật. Nhãn nhị phân cũng không chấm được đúng/sai của mức Vừa/Cao. Kết quả máy đọc được tại [20-MODEL-SELECTION-RESULTS.json](20-MODEL-SELECTION-RESULTS.json).

## Bản được áp dụng

- LR `C=0.3`, seed `20261203`; sau khi khóa họ model, dùng GroupCV trên toàn bộ dữ liệu chọn cấu hình cuối rồi fit đủ 3.854 cửa sổ.
- Ngưỡng **lớp nhị phân nghiên cứu: 0,76**. Đây không phải ngưỡng cảnh báo ứng dụng.
- Model: `shared_lr_all15_wesad_v2`; artifact SHA256 `7a683c3435444a73172d38d85c6eeefe05f806d9891e62487e1b98d4cef27528`.
- Firmware nguồn: `0.5.3-shared32-rr`; telemetry 1.3, lifecycle 3, feature shared32 và policy `shared-alert-v2` không đổi.
- Export nguyên median, cờ thiếu, scaler, hệ số và intercept sang C++; dùng số thực double, không lượng tử hóa trong đợt này.
- [Manifest hiện hành](../../ai/edge_firmware/include/model_generated_shared_active.json) là điểm tra phiên bản/ngưỡng; [interface chung](../../ai/edge_firmware/include/shared_model_active.h) cấp model cho feature probe, runtime và kiểm thử.

Ví dụ raw probability 47%: model LR trả lớp 0 vì dưới 76%; trạng thái ứng dụng cũng Bình thường vì dưới 80%. Với Extra Trees lịch sử ngưỡng 44%, cùng probability đó có thể là lớp 1. Báo cáo cũ không được đổi theo model mới.

## Tốc độ và kích thước

| Bộ tính C++ | Bảng tham số | Thời gian trung bình trên máy tính |
|---|---:|---:|
| LR được chọn | **1.228 byte** | **0,041 µs** |
| Extra Trees cũ đang dùng, 64 cây | 68.140 byte | 0,816 µs |
| Extra Trees được chọn lại trong giao thức mới, 96 cây | 263.372 byte | 2,094 µs |

Đo 100.000 lần bằng cùng harness host. Bảng LR nhỏ hơn bản cũ khoảng 55 lần; bộ tính host nhanh hơn khoảng 20 lần. **Chưa phải số đo ESP**, không bao gồm lấy mẫu, feature, mạng hay độ trễ cửa sổ 60 giây. Không giảm cửa sổ/bước cập nhật chỉ vì model nhẹ hơn.

Parity Python/C++: 4.370 vector, gồm toàn bộ 3.854 cửa sổ và 516 probe số học; 0 sai lớp, sai số xác suất lớn nhất 7,78×10⁻¹⁶. Replay 25 nhóm snapshot thực/815 cửa sổ qua bộ tính feature C++ cho 0 sai lớp. Đây là kiểm tính đồng nhất triển khai, không phải accuracy đo người thật.

## Những luồng đã đồng bộ

| Luồng | Cách xử lý |
|---|---|
| HR và cảm biến | Giữ RR/Kalman, LED, FIFO, TTL và công thức feature đã chốt; không thêm điều kiện HR khắt khe |
| Vòng đời đo | Chưa tiếp xúc không dự đoán; tích lũy 60s, bước 10s; ân hạn 5,2s; allowance HR 15s và nét đứt FE vẫn tách biệt |
| Ngưỡng ứng dụng | Giữ lên Vừa 80%, Cao 90%; hạ Vừa ≤65%; Cao hạ ≤85%/≤65%; quyết định từ ppm |
| Giáo viên | Hai inference thật liên tiếp cách nhau ≥10s; thêm kiểm cùng model/feature/policy, không nối bộ đếm của hai model khác nhau |
| Frontend | Tracker khác model không được hiện như đã xác nhận; đổi model xóa chuỗi biểu đồ đang xem theo cơ chế sẵn có |
| Reset/đổi người | Giữ ACK thực thi, measurement mới và binding người; chọn/nhập mã tự do theo khung hiện có |
| Báo cáo/nhãn/raw | Giữ lịch sử, phiên bản từng bản ghi, revision nhãn, HTTP raw và summary Stop; không sửa kết quả cũ |
| Chạy local | `npm run dev` mở dịch vụ/web; `npm run device:flash` mới nạp firmware |

Kiểm thử native chạy **cả LR mặc định và Extra Trees rollback** qua cùng vòng đời; fixture mới lấy từ serializer C++ sau feature→LR, rồi đi qua schema/DB và MQTT→WebSocket. Không dùng JSON viết tay thay bằng chứng serializer.

## Rollback và giới hạn nghiệm thu

Extra Trees v1 không bị xóa. Profile `esp32s3_shared_v1` bật `ASD_SHARED_MODEL_V1=1`, sử dụng model cũ qua cùng runtime lifecycle mới; không cần khôi phục luồng reset/cảnh báo cũ. Profile `esp32s3_legacy_model` là bản 36 feature khác, không dùng thay rollback shared32 này.

Kiểm phần mềm và trạng thái nạp thực tế nằm tại [biên bản kiểm tra](../verification/model-selection-release-20261203.json). Nếu Windows chưa nhận cổng ESP, không coi source mới là firmware đã chạy trên board. Chỉ đo độ trễ ESP và kiểm trên cổ tay sau khi nạp thật; chưa có cơ sở khẳng định accuracy thực tế đã tăng.

Đã đẩy nhánh `feature/shared-model-selection`, [PR nháp #26 vào dev](https://github.com/namtrungdn310/ASD-EASE/pull/26). Nhánh dựa trên nền PR25 chưa merge; không tự merge vào dev/main. Kiểm trạng thái CI của đúng commit head tại [Checks](https://github.com/namtrungdn310/ASD-EASE/pull/26/checks). Các file Word/ảnh cá nhân ngoài phạm vi được giữ ở local.
