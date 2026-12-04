# Đặc tả API và dữ liệu thiết bị

**Cảnh báo web/mobile — 05/12/2026:** `GET /api/v1/alerts/status` trả thêm `peak_probability`, `peak_at` (UTC) và `peak_timestamp_ms` (thời gian thiết bị) trên mỗi cảnh báo. `probability`/`triggered_at` giữ giá trị lúc ghi nhận; chỉ kết quả AI mới cao hơn trong cùng lượt đo và mức HIGH mới cập nhật đỉnh. Gói lặp, GRACE hoặc lượt đo khác không cập nhật. Tăng đỉnh không tạo cảnh báo/Push mới, không đặt lại thời điểm ghi nhận hay ACK. Dữ liệu cũ dùng xác suất/thời điểm ghi nhận làm mốc ban đầu. Xác nhận qua API dùng chung cho laptop và điện thoại, được lưu trước khi trả kết quả; hai giao diện lấy trạng thái mới khi đang mở.

**Hiện hành — 05/12/2026:** firmware nguồn `0.5.5-shared32-explain`, schema1.3, LR `shared_lr_all15_wesad_v2`; xem [so sánh model](ml/20-LR-EXTRATREES-SELECTION.md), [lifecycle3](contracts/MEASUREMENT_LIFECYCLE_V3.md) và [giải thích mô hình](contracts/INFERENCE_EXPLANATION.md). Ngưỡng lớp lấy từ manifest model hiện hành (0,76), tách khỏi policy ứng dụng 80/90–65/85. Backend theo dõi thêm phiên bản model/feature/policy khi xác nhận cảnh báo; không nối hai inference của hai model khác nhau. Các ghi chú Extra Trees/0.3.x/0.5.0 bên dưới là lịch sử. Model dùng cửa sổ60s, bước10s; telemetry khoảng1Hz. Giữ driver PPG chip200Hz/avg4 → FIFO50Hz, IMU50Hz, GSR20Hz. Phiên bản source không thay bằng chứng đã nạp board.

**Cập nhật 02/12/2026 — báo cáo AI:** API lịch sử, SQLite v2, scope thiết bị/phiên/boot và phân biệt giờ nhận với thời gian thiết bị được mô tả tại [Nhóm 1 — dữ liệu báo cáo](AI_REPORT_DATA_INTEGRITY.md). Không thay telemetry wire/schema firmware trong thay đổi này; lịch sử thiếu không được dựng số đo/lý do thay thế.

**Cập nhật2026-11-09:** telemetry1.2 bổ sung điểm chất lượng kỹ thuật riêng cho HR/GSR/gia tốc/tốc độ xoay.
Firmware0.3.27 giữ bộ HR0.3.26; điểm không phải phần trăm độ chính xác và không thay thuật toán HR.
Đọc [công thức, cấu trúc và giới hạn](contracts/MEASUREMENT_QUALITY_V1_2.md).
Backend/frontend vẫn nhận1.0/1.1; các mốc firmware bên dưới là lịch sử.

Cập nhật: 2026-11-07. Đây là điểm tra cứu chung cho firmware, backend, simulator, frontend và bộ dữ liệu. Phần **dự kiến** là quy tắc phải triển khai ở nhánh sau, không phải chức năng đã chạy.

**Firmware hiện tại0.3.13-led10 trên máy Trung:** đã quay về đối chiếu LED10mA/chip200Hz/avg4/FIFO50Hz sau khi bản0.3.15/400Hz/avg8 cũng chưa có HR cổ tay hợp lệ. Cả hai profile giữ schema1.1/topic/API, bộ HR/quality/guard; profile400Hz không xuất400 mẫu thô/giây. Sửa trôi clock0.3.15 chỉ bật cho PPG400Hz và vẫn có trong repo; timestamp ước lượng không phải bằng chứng HRV. Cần giữ nhãn firmware/profile khi so dữ liệu. **Chưa chọn profile tối ưu hoặc nghiệm thu HR cổ tay.** [Kết quả và giới hạn](integration/05-WRIST-SAMPLING-TRIAL.md). Các phiên bản dưới là lịch sử.

**Firmware hiện tại trên máy Trung: 0.3.12.** Thử bộ hybrid: giữ HR baseline hợp lệ; khi baseline trống, chỉ dùng kết quả MSPTD đã qua kiểm chất lượng và hai lần xác nhận. Phân tích ở task riêng; kết quả bổ sung phải cùng lượt tiếp xúc/lấy mẫu và không quá 1.500 ms, timestamp vẫn là cuối cửa sổ đo. Schema 1.1/topic/đơn vị không đổi, không công bố chỉ số quality giả. Chưa nghiệm thu HR cổ tay; xem [bằng chứng bước 4](integration/05-PPG-FIRMWARE-TRIAL.md). Các phiên bản dưới là lịch sử.

**Bản đang chạy0.3.10 trên máy Trung:** HR ước tính cửa sổ8s/kiểm tra1s, chọn IR/RED đủ điều kiện và cần hai lượt nhất quán; sửa lỗi chọn nửa nhịp khi biên độ xung xen kẽ. Timestamp cuối cửa sổ được chấp nhận, không phải từng nhịp/RR/HRV. Cửa sổ bị từ chối gửi HR=null ngay, không gia hạn số cũ; TTL3s giữ nguyên. PPG chip200Hz/averaging4, FIFO vẫn50Hz; lưu cấu hình firmware khi đối chiếu dữ liệu. Profile IMU6515, schema1.1, topic và đơn vị không đổi. Chưa nghiệm thu HR cổ tay. Xem [bằng chứng](integration/05-SENSOR-RECOVERY.md). Các phiên bản dưới là lịch sử.

**Firmware0.3.2:** [chuỗi đo hiện tại](contracts/SENSOR_ACQUISITION_0_3_2.md) dùng FIFO PPG/IMU, ADC eFuse GSR, gyro bù offset sau đứng yên. Schema1.1/đơn vị/topic không đổi; µS/delta chưa hiệu chuẩn không được công bố hợp lệ. Chưa nạp/đo lại bản này; các mốc dưới là lịch sử.

**Telemetry1.1, firmware0.3.0:** bổ sung gia tốc và tốc độ xoay ba trục cho Dashboard theo [đặc tả IMU](contracts/IMU_TELEMETRY_V1_1.md). Backend/frontend vẫn nhận1.0; bảng và ví dụ1.0 bên dưới được giữ làm tương thích. Control/raw/topic/API URL không đổi. Chờ nạp firmware mới và kiểm tra trên board.

**Triển khai nhánh04, 2026-11-01:** đã có Mosquitto2.0.22/Paho2.1.0, xác thực, nhận telemetry chung HTTP/MQTT, Start/Stop202, lệnh bền/ACK/nonce/đồng bộ và migration SQLite1. Xem [cách chạy](integration/04-SETUP.md), [bàn giao](integration/04-HANDOFF.md). Bảng dưới mô tả mốc d80cc0e trước triển khai; raw lưu bền/JCS/đối chiếu đủ dữ liệu vẫn thuộc06.

**Code nhánh05, 2026-11-03:** ESP-MQTT, serializer và máy trạng thái C++ đã có ở nhánh completion; kiểm tra native/broker không thay nghiệm thu ESP32. Board đang ở chỗ Tân, trạng thái WAITING_HARDWARE. Xem [bàn giao05](integration/05-HANDOFF.md), [cách chạy](integration/05-SETUP.md), [kiểm tra](integration/05-VERIFICATION.md). Giữ protocol1.0, chưa có raw07.

## Hiện có và dự kiến

| Thành phần | Hiện có ở d80cc0e | Mục tiêu |
|---|---|---|
| HTTP telemetry | Kiểm tra Pydantic, cập nhật thiết bị/sự kiện và phát WebSocket; không lưu mọi snapshot thành một hàng DB | Nhận HTTP/MQTT qua chung nghiệp vụ, thêm xác thực ở 04 |
| MQTT | Chưa có broker/client/điều khiển | Mosquitto cục bộ, MQTT 3.1.1 ở 04–05 |
| HTTP raw | Thêm batch vào JSONL, chưa bảo đảm chống trùng/quyền sở hữu phiên/lưu bền | Mỗi batch một file và chỉ mục ở 06–07 |
| Start/Stop | Tạo phiên, ghi thời điểm dừng; Start trả 200, ID lặp trả 409 | Lệnh bền trong DB, trạng thái mong muốn/thực tế và ACK ở 04 |
| Chi tiết/xuất bản ghi | Chưa hoàn chỉnh | Đặc tả response trước khi làm 08–09 |

Quy tắc đích nằm trong [nhận dữ liệu](contracts/INGESTION_V1.md) và [điều khiển MQTT](contracts/MQTT_CONTROL.md). Xem thêm [ánh xạ driver](contracts/DRIVER_MAPPING.md), [mẫu JSON](contracts/examples.json), [hướng dẫn đọc](contracts/README.md), [bàn giao 03](integration/03-HANDOFF.md).

Giữ URL /api/v1. Telemetry nhận1.0/1.1; raw giữ1.0. Control có phiên bản riêng. Đổi giao thức không tự đổi phiên bản; thay đổi làm mất tương thích phải có kế hoạch cập nhật các bên.

JSON dùng UTF-8. Hiện model chỉ cấm trường lạ ở cấp gốc telemetry/raw, chưa cấm đầy đủ ở cấp lồng nhau hoặc chặn mọi trường hợp ép kiểu/sai giới hạn mẫu.

Hai schema telemetry.py/raw_batch.py giữ làm tương thích. Runtime telemetry04 dùng `schemas/ingestion.py`: ID allowlist, nguồn khai rõ, số nguyên JSON chặt, số đo không ép chuỗi/bool, cấm trường lạ mọi cấp và không nhận NaN/Infinity/khoá lặp. Raw mới thêm quyền/phiên/giới hạn byte; kiểm tra mẫu chặt ở06.

## Xác thực ở nhánh04

- Thiết bị HTTP: Bearer token riêng, nguồn/ID từ registry. Mỗi identity chọn transport=http hoặc mqtt; không nhận hai transport cho cùng luồng telemetry.
- Người vận hành: Bearer token riêng hoặc cookie HttpOnly từ POST `/api/v1/auth/login` với body `{ "token": "<nhập từ file local>" }`. Không đưa token vào VITE_*, URL hoặc localStorage. POST cookie/WS kiểm tra Origin; cookie hết hạn1 giờ.
- GET `/health` công khai; GET `/health/mqtt` và API dữ liệu/điều khiển cần quyền người vận hành. WS `/ws/live` dùng cookie hoặc header Bearer cho công cụ kiểm thử.
- Simulator HTTP thêm POST `/devices/sync` (STATE_REQUEST→STATE_RESPONSE), POST `/devices/ack` (ACK→accepted), cùng token thiết bị. Firmware MQTT dùng topic, không poll các đường HTTP này.
- Start/Stop giữ body đã chốt; trả202 khi đang chờ, lặp trả cùng phiên/lệnh; trả200 khi đã giải quyết. Response có vòng đời/mốc giờ/cutoff/đủ dữ liệu như INGESTION_V1. `started_at` có thể null trước STARTED ACK.
- `recording_complete` không được suy từ STOPPED. Simulator telemetry-only báo RAW_RECORDING_DISABLED. Raw có summary nhưng chưa đối chiếu sẽ chờ drain rồi incomplete ở04.

## Thời gian

Trong phiên, timestamp_ms/start_timestamp_ms là mili giây từ mốc bắt đầu thu trên thiết bị, không phải giờ nhận HTTP/MQTT. Telemetry ngoài phiên dùng thời gian từ lúc boot theo quy tắc đồng bộ dự kiến.

Mẫu thứ i có thời gian start_timestamp_ms + i*1000/sample_rate_hz; mẫu đầu các luồng phải cùng mốc. Mẫu thiếu giữ null tại đúng vị trí. Raw 1.0 không giữ được jitter tuỳ ý; file giả lập có thể lưu timestamp riêng. Đây là quy ước, chưa phải số đo board. Xem [thời gian và lấy mẫu](contracts/INGESTION_V1.md#clock-and-sampling).

## Telemetry — POST /api/v1/telemetry

Nhịp gửi phát triển mặc định 1 Hz, có thể cấu hình. Hiện HTTP trả 202 khi kiểm tra schema đạt; gửi MQTT ở nhánh 04–05 sẽ dùng cùng cấu trúc JSON.

| Trường | Kiểu, đơn vị, giới hạn | Khi thiếu/chưa hợp lệ |
|---|---|---|
| schema_version | Chuỗi đúng 1.0 | Bắt buộc |
| device_id | Chuỗi ID, tối đa 64 ký tự | Bắt buộc |
| session_id | Chuỗi ID tối đa 64 hoặc null | Null khi không có phiên |
| timestamp_ms | Số nguyên ms >=0 | Theo mốc phiên hoặc boot |
| data_origin | DEVICE/SYNTHETIC | Phải khai rõ; giá trị khai báo không thay xác thực nguồn |
| hr_bpm | Số 20–240 bpm hoặc null | Chưa đo, lỗi hoặc cũ thì null |
| gsr.raw | Số nguyên ADC 0–4095 hoặc null | Chưa có thì null; không phải độ dẫn |
| gsr.delta | Tỷ lệ so với mức nền hoặc null | Null khi chưa có mức nền đáng tin |
| movement.score | Số 0–1 hoặc null | Firmware0.2.1 tính motion-rms-v1 từ MPU6050; thiếu/lỗi/cũ thì null, xem [định nghĩa](contracts/MOVEMENT_SCORE.md) |
| signal_quality.ppg/gsr/imu | Số 0–1 | Chỉ số kỹ thuật, không mặc định là chất lượng đã đo |
| prediction.probability | Số 0–1 hoặc null | Chưa có mô hình hoặc không đủ chất lượng thì null |
| prediction.state | NORMAL/ATTENTION/UNCERTAIN/CALIBRATING | Chỉ trạng thái kỹ thuật |
| firmware_version | Chuỗi phiên bản | Simulator dùng simulator-* |
| model_version | Chuỗi phiên bản hoặc none | none nghĩa chưa có mô hình trên thiết bị |

Ví dụ giả lập cũ dưới đây có điểm/trạng thái được gán để thử phần mềm, không phải suy luận thật. Với DEVICE chưa có mô hình, quy tắc đích yêu cầu probability=null và CALIBRATING/UNCERTAIN.

```json
{"schema_version":"1.0","device_id":"SIM-001","session_id":"SYN-SESSION001","timestamp_ms":0,"data_origin":"SYNTHETIC","hr_bpm":78.4,"gsr":{"raw":1842,"delta":0.13},"movement":{"score":0.42},"signal_quality":{"ppg":0.91,"gsr":0.87,"imu":1.0},"prediction":{"probability":0.74,"state":"ATTENTION"},"firmware_version":"simulator-0.1.0","model_version":"none"}
```

## Raw — POST /api/v1/raw-batch

Raw vẫn đi HTTP. Simulator mặc định PPG100/IMU50/GSR20 Hz. Firmware hiện cấu hình PPG chip100, averaging2 → FIFO50 Hz danh định, IMU50/GSR20; chưa có phép đo xác nhận.

Hiện append JSONL thành công trả 202, chưa chứng minh đã lưu bền và chống trùng. ACK đích nằm trong [quy tắc nhận dữ liệu](contracts/INGESTION_V1.md).

| Trường | Kiểu, đơn vị, giới hạn đích | Ghi chú |
|---|---|---|
| schema_version/device_id/session_id | Chuỗi, như trên | session_id bắt buộc; kiểm tra phiên/quyền còn phải triển khai |
| batch_id | Số nguyên >=0 | Tăng trong phiên |
| start_timestamp_ms | Số nguyên ms >=0 | Thời gian mẫu đầu của mọi luồng |
| data_origin | DEVICE/SYNTHETIC | Nguồn phải khớp phiên/thiết bị |
| ppg.sample_rate_hz | Số Hz >0 | Tốc độ dùng để dựng lại thời gian |
| ppg.red/ir | Mảng số đếm nguyên 0–262143 hoặc null | Hai mảng cùng độ dài |
| imu.sample_rate_hz | Số Hz >0 | Tốc độ IMU |
| imu.ax/ay/az | Mảng gia tốc, g hoặc null | Cùng độ dài cả sáu trục |
| imu.gx/gy/gz | Mảng vận tốc góc, degrees/s hoặc null | Cùng quy tắc mẫu thiếu |
| gsr.sample_rate_hz | Số Hz >0 | Tốc độ GSR |
| gsr.adc | Mảng ADC nguyên 0–4095 hoặc null | Không phải độ dẫn đã hiệu chuẩn |

Bảng nêu đơn vị/giới hạn cần đạt. Sample=int|float|None hiện chưa kiểm tra đầy đủ giới hạn và kiểu theo từng cảm biến; không nhầm đặc tả với kiểm tra đã có.

## API hiện có khác

| Phương thức | Đường dẫn | Vai trò |
|---|---|---|
| GET | /api/v1/health | Kiểm tra backend |
| GET | /api/v1/devices | Thông tin thiết bị và lần nhận gần nhất |
| POST | /api/v1/sessions/start | Yêu cầu bắt đầu phiên |
| POST | /api/v1/sessions/stop | Yêu cầu dừng phiên |
| GET | /api/v1/sessions | Danh sách phiên |
| POST | /api/v1/annotations | Lưu chú thích nghiên cứu |
| GET | /api/v1/events | Danh sách sự kiện kỹ thuật |
| WS | /api/v1/ws/live | Phát telemetry được chấp nhận |

Khi triển khai, cập nhật đặc tả, Pydantic, TypeScript, C++ và simulator liên quan. Không tự sửa payload 1.0 để nhét thêm trường hoặc phá khả năng phát lại dữ liệu cũ.

## Bổ sung hardening — 03/12/2026

- Schema1.3 giữ metadata inference cũ, nhận thêm `lifecycle` tùy chọn, version1: `window_seconds`0..60, `next_inference_ms`0..60000, `observed_at_boot_ms`, `window_end_boot_ms`, `tier`NONE/MODERATE/HIGH. Đây là đồng hồ boot; không nhầm với timestamp theo phiên. Shared32 dùng `shared-stress-1hz-v1` + `shared-model-v1`. Sequence0 chỉ cho warm-up có lifecycle và xác suất null. Payload1.0–1.2 vẫn đọc được.
- WebSocket nhận `?device_id=…`; lọc trước queue latest-only để thiết bị khác không thay gói của thiết bị đang xem. Không có query giữ khả năng tương thích cũ. Cookie/quyền vẫn bắt buộc.
- Reset: POST `/api/v1/devices/{id}/ai-reset` trả command_id/PENDING; GET cùng đường dẫn thêm `/{command_id}` để xem PENDING/APPLIED/TIMED_OUT. Firmware nhận AI_RESET trên topic `ai/reset`, kiểm boot/connection/request/lease; chỉ phát AI_RESET_ACK/APPLIED trên topic `ack` sau khi sensing đã reset. PUBACK hoặc HTTP200 không thay ACK này. Mất trạng thái qua backend restart có thể trả404; không suy thành APPLIED.
- Kết nối theo dõi mới gửi body `{restart_capture:true, monitoring_id:"<UUID>"}` tới API reset. Backend dùng AI_RESET1.1/SAME_SUBJECT, chờ ACK có measurement_id mới và đặt lại cổng hiệu chuẩn60s cho gán nhãn. monitoring_id dùng để phân biệt lần kết nối, không đưa vào MQTT telemetry. READY của lượt cũ không mở lại cổng trong lúc chờ/lỗi reset. Nút đo lại cửa sổ cùng người không đặt restart_capture nên giữ chính sách hiệu chuẩn ban đầu đã chốt.
- GET `/api/v1/health/ready` có quyền operator, tách HTTP/DB/broker/sync/fresh-device. Web có thể mở khi ESP chưa online.
- Capture theo `post-initial-calibration-v1` bắt đầu sau xác nhận đủ60s đầu, không đợi xác suất stress hoặc HR chất lượng cao. HR thiếu riêng lẻ không chặn GSR/IMU; GRACE tạm ngừng đưa mẫu vào lượt, hết ân hạn/measurement do mất đeo đóng lượt. History/raw vẫn giữ dữ liệu. `Bỏ qua` giữ PENDING_REVIEW, chỉ gán nhãn lượt đã đóng; [quy tắc đầy đủ](integration/POST_CALIBRATION_CAPTURE.md).
- GET/POST `/api/v1/dataset/captures/{id}/annotations` đọc/thêm revision. POST cần `expected_revision`, subject_id, source, reason và intervals[start_ms,end_ms) không chồng lấn. Cửa sổ train không được bắc qua khoảng nhãn. Dữ liệu số đo không bị sửa theo nhãn.
- GET `/api/v1/dataset/subjects` trả nhóm/trường, mã người đã biết và `next_subject_id`; POST `/api/v1/dataset/subject-groups` với `{name}` thêm trường. Cả hai cần operator auth. Khi gán nhãn, `subject_group_id` và `create_subject=true` đăng ký mã mới cùng transaction; mã đã bị lượt khác dùng trả409 `SUBJECT_CODE_CHANGED_REFRESH`. Đo lại người cũ dùng mã cũ, không đăng ký thêm. Các trường này là tùy chọn để giữ tương thích API trước.
- Export có annotation dùng `asd-labeled-snapshots-v2`, lưu lịch sử trong `metadata.annotation_revisions` và hash JCS toàn bản ghi. Nhãn/context cấp đầu giữ thông tin ban đầu; với v2 phải đọc revision mới nhất, không dùng nhãn cấp đầu gán cho mọi window. Import v1 cũ còn được hỗ trợ. Export/import không tự huấn luyện hoặc deploy model.
- Công cụ `scripts/capture_exchange.py` ghi tuần tự từng trang; giữ `.partial` nếu lỗi. Endpoint `/dataset/captures/imported?after_key=…` phân trang bản nhập. Các gói snapshot khoảng1Hz khác mẫu cảm biến50/50/20Hz và khác raw waveform.
- MigrationDB5 thêm index báo cáo/sequence. Xóa báo cáo chỉ xóa view/sự kiện, giữ telemetry history dùng cho capture. Không tự xóa dữ liệu người thật hoặc thay durability để tăng tốc.
- GET `/api/v1/sessions` nhận `device_id`, `limit` mặc định100/tối đa500 và `offset`; ưu tiên phiên đang hoạt động. Start/Stop dùng worker sở hữu Session riêng.
- Raw1.0 kiểm rate nguyên1..1000Hz; PPG18bit; IMU gia tốc g±2, xoay±250°/s theo profile hiện có; ADC12bit. Không ép chuỗi/bool thành số; null giữ vị trí theo cặp/6 trục. Lưu bền/JCS/chống trùng thuộc runtime hiện tại; mô tả raw “chưa lưu bền” bên trên là mốc lịch sử.
- Label response mới ghi `storage=backend_history`, `sample_kind=telemetry_snapshot`; không trả tên CSV/JSONL như thể đã tạo file. Summary hiển thị người/nhãn theo revision mới nhất; nhãn trộn khoảng trả null thay vì dùng nhãn ban đầu.

# Cập nhật vòng đời đo shared32

Hành vi hiện hành của firmware0.5.2, lifecycle3 và policy `shared-alert-v2` nằm trong [hợp đồng vòng đời đo](contracts/MEASUREMENT_LIFECYCLE_V3.md). Telemetry gốc vẫn1.3; bộ nhận giữ compatibility lifecycle1/2. Ngưỡng cảnh báo80/90%, hysteresis65/85% và xác nhận hai inference10s có phiên bản riêng với lớp model nhị phân0,44. Các đặc tả cũ bên dưới giữ để đọc dữ liệu lịch sử.

## Lọc và xóa báo cáo AI theo ngày/tháng

- GET `/api/v1/reports/ai` giữ `device_id`, `page`, `page_size`. Bỏ bộ lọc để xem tất cả; dùng cặp `period_kind=day&period=2026-12-03` hoặc `period_kind=month&period=2026-12` để lọc. Ngày nhận gói tính theo giờ Việt Nam (`Asia/Ho_Chi_Minh`), khoảng đầu kỳ có tính, đầu kỳ sau không tính. Ngày/tháng sai trả 422, không tự chuyển sang xem tất cả.
- Mỗi bản ghi là một đợt cảnh báo liên tục, tách khi đổi mức/phiên/lượt đo hoặc qua 0 giờ Việt Nam. `record_count` là số gói của đợt; `total` là số đợt trong bộ lọc, được tính trước phân trang. View báo cáo cũ được dựng lại một lần từ sự kiện đã có, giữ nguyên snapshot và nhãn.
- Response thêm `period_kind`, `period`, `timezone`, `through_event_id`, `scope_revision`. Hai trường cuối chốt phạm vi xác nhận xóa; không thay ngưỡng hoặc kết quả model.
- DELETE `/api/v1/reports/ai` bắt buộc có `device_id`, cặp ngày/tháng, `through_event_id`, `scope_revision` và `expected_count` lấy từ GET. Không còn xóa tất cả khi bỏ bộ lọc. Các gói đến sau mốc xác nhận được giữ, kể cả đang nối tiếp cùng đợt. Xác nhận cũ sau một lần xóa khác hoặc số đợt không khớp trả 409; cần tải lại danh sách.
- Kết quả xóa gồm `ok`, `deleted_reports` (số đợt), `deleted_packets` (số sự kiện). Chỉ xóa sự kiện báo cáo trong phạm vi; giữ telemetry history, raw, capture và nhãn huấn luyện. View/cursor được đồng bộ trong cùng transaction để dữ liệu đã xóa không tự xuất hiện lại. Người vận hành hoặc điện thoại đã ghép được xóa ngày/tháng; điện thoại chỉ xóa cho thiết bị được cấp, với Origin và phiên hợp lệ.



### Xóa tất cả báo cáo của thiết bị — 05/12/2026

- DELETE `/api/v1/reports/ai/all` yêu cầu `device_id`, `through_event_id`, `expected_count`, `scope_revision` từ lần GET danh sách. Đây là thao tác riêng, không tự suy ra xóa tất cả khi thiếu bộ lọc ngày/tháng.
- Người vận hành hoặc điện thoại đã ghép được thực hiện. Điện thoại chỉ xóa của thiết bị trong phiên được cấp; bắt buộc Origin hợp lệ. Phiên hết hạn/thu hồi không được xóa.
- Giao diện có xác nhận số báo cáo và thiết bị. Không xóa dữ liệu telemetry, raw hoặc nhãn. Gói mới sau mốc xác nhận được giữ; xác nhận cũ/số lượng sai trả 409.

### Cảnh báo chờ xác nhận và báo cáo mobile — 05/12/2026

- GET `/api/v1/alerts/status?device_id=...` thêm `pending_alert`: cảnh báo LIVE_AI mới nhất chưa xác nhận của thiết bị, hoặc `null`. Trường này độc lập với `tracker.active_alert`, trạng thái đo và danh sách gần nhất. Được khôi phục từ DB sau khi backend khởi động lại; chỉ bỏ khỏi nhóm chờ khi ACK đã lưu thành công. ACK lỗi lưu DB không làm mất yêu cầu hỗ trợ.
- Khung xác nhận trên laptop/mobile dùng `pending_alert`; chuông và dấu đỏ vẫn dựa vào cảnh báo live đúng lượt đo. Cảnh báo cũ không khởi động lại chuông trong hiệu chuẩn. ACK từ một màn hình được phản ánh ở màn hình còn lại qua polling hiện có.
- Xác suất hiển thị đến một chữ số thập phân, bỏ phần dư thay vì làm tròn qua ngưỡng. Ví dụ `0.896781` hiện `89,6%`, `0.9` hiện `90%`; không thay xác suất, ngưỡng hoặc hysteresis của model.
- Mobile lấy `page_size=2`, desktop giữ `10`. Bộ lọc ngày/tháng và số lượng xác nhận xóa tính trên toàn bộ phạm vi, không chỉ trang hiện tại. Chạm bản ghi một lần sẽ cuộn tới chi tiết sau khi dữ liệu chi tiết đã tải.
- Nhãn hoạt động chỉ có `Chờ đo` và `Đang hoạt động`. Hiệu chuẩn 60 giây hiển thị `Đang hoạt động`, nội dung trạng thái vẫn cho biết đang hiệu chuẩn và thời gian còn lại; không hiển thị xác suất trong lúc đó.
