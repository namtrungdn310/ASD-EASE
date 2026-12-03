# Vòng đời đo và cảnh báo shared32

Phiên bản nguồn hiện hành: firmware **0.5.3-shared32-rr**, telemetry **1.3**, lifecycle **3**, policy **shared-alert-v2**; model **shared_lr_all15_wesad_v2**. Feature và hành vi vòng đời giữ nguyên. [Bằng chứng chọn model](../ml/20-LR-EXTRATREES-SELECTION.md). Không viết lại dữ liệu lịch sử; số phiên bản source không chứng minh đã nạp board.

## Phân biệt ba kết quả

- `raw_probability`: xác suất thô từ model đang chạy, chưa áp policy cảnh báo.
- `model_class`: lớp nhị phân nghiên cứu; ngưỡng trong manifest hiện hành là0,76 cho LR, còn Extra Trees lịch sử là0,44. Không phải mức độ nghiêm trọng.
- `prediction.state` và `lifecycle.tier`: trạng thái ứng dụng sau hysteresis do Trung chốt. LR có xác suất47% thuộc lớp0 và Dashboard **Bình thường**; Extra Trees cũ có thể trả lớp1 tại cùng xác suất. Giữ phiên bản khi đọc lịch sử.

Quyết định policy dùng số nguyên `probability_ppm = floor(p × 1.000.000 + 0,5)`. `prediction.probability = probability_ppm / 1.000.000`; chỉ làm tròn phần trăm khi hiển thị. Độ phân giải policy là0,0001 điểm phần trăm, không lấy số phần trăm nguyên trên UI để ra quyết định. Fixtures biên dùng chung: [alert_policy_v2.json](alert_policy_v2.json).

## Metadata lifecycle3

Giữ các trường v2: `version`, `window_seconds`, `next_inference_ms`, `observed_at_boot_ms`, `window_end_boot_ms`, `tier`, `grace_remaining_ms`. Thêm:

| Trường | Nghĩa |
|---|---|
| `measurement_id` | Chuỗi ID tăng trong một boot, đổi khi reset/hết ân hạn/đổi người; khác với session DB |
| `measurement_state` | WAITING, WARMING, READY, GRACE hoặc WAITING_HR |
| `reset_reason` | BOOT, OPERATOR, WEAR_LOST, HR_EXPIRED, NEW_SUBJECT; SESSION_CHANGED dành tương thích sau này |
| `window_start_boot_ms` | `max(0, window_end_boot_ms - 60000)` |
| `hr_measured_at_boot_ms` | Mốc HR đo thật trên ESP, hoặc null; không phải thời gian publish |
| `probability_ppm` | Xác suất canonical khi có kết quả ứng dụng, ngoài ra null |
| `model_class` | Lớp model0/1 khi có inference, ngoài ra null |

`window_end ≤ evaluated_at ≤ observed_at`. READY cần cửa sổ60s và inference thật. WARMING/WAITING không có probability/tier cũ; GRACE có thể giữ kết quả trước kèm tuổi, nhưng không chạy model hoặc xác nhận cảnh báo mới.

Các packet mẫu lịch sử [lifecycle_v3_examples.json](lifecycle_v3_examples.json) và [packet LR hiện hành](lifecycle_v3_selected_example.json) được serializer C++ xuất trực tiếp, không viết lại bằng Python. CI kiểm C++→Pydantic/DB, MQTT→WebSocket và frontend giải mã các packet đó. Bộ đếm HIGH backend/FE phải cùng device/session/boot/measurement và model/feature/policy; đổi phiên bản hủy bộ đếm chưa xác nhận, giữ cảnh báo cũ chưa ACK.

## Vòng đời

1. Chưa có tiếp xúc: WAITING, không dự đoán từ GSR/IMU khi thiết bị nằm trên bàn.
2. Điều kiện tiếp xúc hiện có được đáp ứng: WARMING, tích lũy60s hoạt động. Không thêm cổng chất lượng HR mới.
3. Mất tiếp xúc ngắn: GRACE5200ms; tiến độ đo tạm dừng, dữ liệu thiếu vẫn giữ thiếu. Hồi phục trước hạn tiếp tục cửa sổ, không nén timestamp.
4. Hết ân hạn: xóa cửa sổ/tier, đổi measurement ID, chờ đo lại. Không chuyển thành Bình thường.
5. Đủ60s nhưng chưa có HR phù hợp: WAITING_HR; không kẹt “hiệu chuẩn0s”.
6. READY: tính model trên cửa sổ60s, bước10s; `sequence` chỉ tăng khi thực sự chạy model.

HR mới dùng TTL3s từ mốc đo thật. AI cho phép khoảng ngắt HR tối đa15s theo logic hiện tại; mẫu thiếu không được điền vào feature. Nét đứt FE cũng tối đa15s nhưng chỉ là lớp trình bày, không ghi ngược vào AI/DB/dataset và không làm tăng số mẫu thật.

Đổi Bình thường/Vừa/Cao không khởi động lại60s hoặc sinh grace5s. FE nội suy countdown bằng đồng hồ monotonic, khóa deadline để jitter không làm số tăng ngược; hết countdown không tự tạo dự đoán hay cảnh báo.

## Cảnh báo giáo viên

- Từ NONE: ≥80% lên MODERATE, ≥90% lên HIGH.
- Từ MODERATE: ≤65% về NONE, ≥90% lên HIGH; khoảng còn lại giữ MODERATE.
- Từ HIGH: ≤65% về NONE, >65% đến85% về MODERATE, >85% giữ HIGH.
- Cảnh báo cần **hai inference liên tiếp khác sequence, cùng lần đo, cách nhau ít nhất10s**, vẫn HIGH. Ví dụ92%→87% hợp lệ;92%→85% hủy bộ đếm.
- Telemetry lặp1Hz, API poll hoặc đồng hồ UI hết10s không xác nhận thay inference thứ hai. Bỏ lỡ inference, grace, reset hoặc gap live>5s làm đứt bộ đếm chưa báo.
- Backend dùng thời gian thiết bị cho khoảng inference, đồng hồ monotonic host cho gap nhận. Restart không mang bộ đếm cũ sang. Cooldown120s/ACK/snooze được giữ.
- Chưa xác định không phải đã dịu lại. Cảnh báo chưa ACK được giữ dù mất đo; đo mới/người mới không tự đánh dấu cảnh báo của người trước đã bình thường.

## Reset và người đeo

Giao diện hiện nhập mã người tại biểu mẫu **sau đo**, không còn hộp bắt nhập trước đo. Lượt mới dùng policy `post-initial-calibration-v1`, lưu mốc xác nhận hiệu chuẩn trên backend; reset OPERATOR không mở gate trước khi đủ60s, mất đeo/boot/model/người mới cần xác nhận lại. GRACE không đưa mẫu vào lượt gán nhãn nhưng history/raw vẫn giữ. [Đặc tả thu sau hiệu chuẩn](../integration/POST_CALIBRATION_CAPTURE.md). API NEW_SUBJECT bên dưới vẫn được giữ cho client tương thích, không phải bước bắt buộc trên Dashboard.

Reset cùng người vẫn nhận AI_RESET1.0 để tương thích. Sau khi sensing tạo snapshot mới, ESP mới ACK. FE chờ measurement mới, không chỉ che ba gói rồi nhận lại metadataHIGH cũ.

Đổi người sử dụng AI_RESET **1.1**, thêm `reset_kind=NEW_SUBJECT`. ACK1.1 thêm `reset_kind` và `measurement_id` đã áp dụng. Không thay cấu trúc START/STOP1.0. ID lệnh, boot/connection/request nonce, lease và chống lặp vẫn được kiểm.

`POST /api/v1/devices/{id}/ai-reset` có thể nhận:

```json
{"reset_kind":"NEW_SUBJECT","subject_id":"REAL_P04"}
```

Mã chỉ là ví dụ; người dùng được chọn mã có sẵn hoặc nhập mã mới, không bị bắt đầu từP04. API cần board đã phát lifecycle3 trong boot hiện tại. Trước ACK chưa đổi binding người; ACK đúng mới đóng lượt thu cũ và lưu binding người/lần đo trong transaction. Số đo vẫn lưu history trong khoảng chờ, không gán nhầm vào người cũ. Đổi người xóa prior HR/Kalman/PPG và cửa sổ AI; không khởi động lại bus hay mạng. Sửa nhãn lịch sử không kích thao tác này.

## Raw riêng với snapshot

Firmware dùng observer thật của PPG/IMU và lần đọc GSR mới, trước EMA; live/feature hiện tại giữ nguyên. Raw1.0: PPG50Hz RED/IR, IMU50Hz gia tốc **g**, xoay **°/s**, GSR20Hz ADC. Snapshot Dashboard gia tốc vẫn là **m/s²**. Không đảo thêm trục hoặc thay điện áp vào ADC.

- Batch chuẩn1s; giữ thêm200ms để nhận phần FIFO đến muộn quanh ranh giới. Gói cuối theo lưới100ms chung của cả ba rate, cutoff không vượt Stop thật; đuôi dưới100ms nằm ngoài timeline raw đã chốt.
- Vị trí mẫu chưa có là null; PPG mất theo cặp, IMU mất cả6 trục. Không nhân giá trị cache để đủ rate.
- Queue4 batch, bộ đang nhận và bộ giây kế tiếp có dung lượng cố định. Chưa có HTTP202 hợp lệ thì giữ nguyên batch để retry; đầy queue ghi dropped ranges/counts, không ghi “đã lưu”.
- HTTP có task riêng, timeout1,5s connect/2s đọc, backoff có giới hạn; không chờ ở sensing hoặc MQTT. Lỗi4xx có khoảng nghỉ30s và giữ batch, không xóa dữ liệu như đã giao.
- Backend chuẩn hóa JCS, hash, fsync/DB rồi mới trả202. STOP gửi summary bất biến, cutoff/count/drop; backend chỉ `recording_complete=true` sau đối chiếu đầy đủ. Reset nguồn điện không có lưu flash dự phòng, không hứa không mất raw.
- Cấu hình local dùng cổng LAN8003 riêng; API browser vẫn loopback8002. Token HTTP của DEVICE khác token operator, không nằm trong JS/VITE/Git. Ngoài ngoại lệ LAN riêng phải dùng TLS/CA kiểm tra hostname.

Ngắt kết nối ở Dashboard chỉ ngắt theo dõi trang. Nó không Stop ESP/raw. Dữ liệu giữ trên backend; không có chính sách tự xóa dữ liệu nghiên cứu hoặc raw đang mở.
