# Kế hoạch rà soát và hoàn thiện toàn hệ thống ASD-EASE

> Cập nhật03/12/2026: sau rà soát tích hợp, Trung chốt lại ngưỡng hysteresis, hai kết quả AI cách10s và yêu cầu xử lý kĩ timer60s/5s. Xem [kế hoạch nối lại toàn luồng](SYSTEM_LIFECYCLE_RECONCILIATION_PLAN.md) và [nhật ký triển khai](SYSTEM_LIFECYCLE_EXECUTION.md). Các quyết định tương ứng trong kế hoạch mới được ưu tiên; bằng chứng lịch sử dưới đây giữ nguyên bối cảnh.

Ngày lập: **02/12/2026**, giờ Việt Nam. **Trung đã duyệt triển khai toàn bộ nhóm ngày03/12/2026.** Kết quả thực hiện, bản đã nạp và những kiểm tra chưa đủ bằng chứng được cập nhật tại [nhật ký triển khai](SYSTEM_HARDENING_EXECUTION.md). Các số baseline và phát hiện bên dưới giữ bối cảnh lúc lập kế hoạch.

## 1. Phạm vi và quyết định phải giữ

Rà toàn luồng **cảm biến → xử lý HR/Kalman → feature → AI trên ESP → MQTT → backend/DB → WebSocket → Dashboard/báo cáo/cảnh báo**; gồm cả Start/Stop, reconnect, reset AI và thu/gán nhãn dữ liệu.

- Giữ giao diện đã chốt: sidebar, trang Thiết bị/Báo cáo AI, bốn thẻ cảm biến và thẻ AI. Chỉ sửa tính nhất quán, bố cục bị lỗi, tương tác và hiệu năng; không thiết kế giao diện mới.
- **Cập nhật theo Trung:** biểu đồ live giữ **60 giây, 6 khoảng × 10 giây, 7 mốc OX**. Phù hợp cửa sổ model 60 giây, bước suy luận 10 giây. Không đổi về 4 × 15 giây. Bước suy luận và số gói telemetry là hai khái niệm riêng.
- Giữ bộ dò RR đang được chọn làm nguồn HR chính. Tối ưu bộ lọc trên nguồn này, không thay bằng thuật toán khác rồi gọi là tối ưu. Không thêm thời gian chờ/điều kiện khiến HR khó xuất hiện hơn.
- Không sửa phần cứng, ép cảm biến xuống cổ tay, đổi GPIO hoặc tăng dòng LED hàng loạt. Thử phần mềm trước trên dữ liệu có sẵn; đo lại trên ESP ở mốc nghiệm thu riêng.
- Không ép HR về 60–80/75 bpm hoặc nhịp Trung từng đếm. Không nâng % chất lượng cho đẹp. Nét đứt trên FE là giá trị duy trì ở lớp trình bày, không phải mẫu đo mới hay dữ liệu train.
- Dùng **WESAD + REAL_P01–P03 + THCS001–012** và nhãn đã được Trung xác nhận. Không yêu cầu thu thêm để hoàn thành các nhóm bên dưới. Không đưa giới tính, tên, mã người hoặc thông tin ASD vào feature.
- Khi thu bổ sung: tự chọn/nhập mã người trong khung hiện có. Cùng một người giữ mã cũ, người khác có mã riêng; **không bắt buộc từ REAL_P04**.
- `npm run dev` khởi động dịch vụ/web; **không tự nạp ESP**. Build/upload qua `npm run device:flash`. Nút Kết nối/Ngắt kết nối trên web điều khiển việc theo dõi; không đồng nghĩa bật/tắt phần cứng hoặc kết thúc phiên thu trên backend.
- Không xóa dữ liệu gốc, notebook, artifact nghiên cứu đã khóa hoặc luồng đang dùng khi chưa có bằng chứng thay thế. Không tự merge vào main.

## 2. Điểm xuất phát và mức độ rà soát

Workspace được rà trên `feature/system-completion`, HEAD `843f743cb9c251b6ee0e421c649ca7107de26a4b`, **có nhiều thay đổi và file mới chưa commit**. Vì vậy chỉ SHA của HEAD chưa mô tả đủ code đang chạy. Trước khi triển khai phải lưu manifest/hash của cả working tree và chia các thay đổi đang có thành commit có thể review; không reset/stash/xóa để làm sạch hình thức.

Đã đọc trực tiếp các đường xử lý chính, đối chiếu schema/producer/consumer và chạy kiểm thử ở mục 3. Danh sách file, số dòng và mức kiểm nằm trong [bảng kiểm kê](SYSTEM_REVIEW_FILE_INVENTORY.md). Các file còn ghi `INDEX` cần tiếp tục đọc đủ các nhánh xử lý khi làm nhóm tương ứng; **không coi kiểm kê hoặc test xanh là bằng chứng mọi dòng đã được kiểm thủ công**. Trọng số/header sinh tự động cần kiểm provenance, hash, cấu trúc và parity, không duyệt từng con số bằng mắt.

Phạm vi kiểm kê hiện có **327 file / 59.618 dòng vật lý**, gồm output JSON của notebook; 71 file đã đọc luồng liên quan, 246 file mới ở mức kiểm kê/quét, 3 artifact số và 7 notebook khóa. Đây là bản rà sâu các đường chính để lập kế hoạch, chưa phải chứng nhận toàn bộ 59.618 dòng không còn lỗi.

### Cách hoàn tất yêu cầu rà từng dòng khi triển khai

Trước sửa một nhóm, đi hết từng file thuộc nhóm trong bảng kiểm kê, ghi phạm vi dòng/hàm đã đọc và kết quả. Với mỗi hàm có I/O hoặc state: liệt kê caller, input hợp lệ/không hợp lệ, đơn vị/clock, mutation/transaction, thread/task sở hữu, timeout/cancel/retry, null/missing, idempotency, cleanup và output đến consumer nào. Với hàm toán: kiểm công thức, miền giá trị, precision, overflow, NaN, update/reset và parity. Với UI: kiểm state/race, loading/error/disabled, keyboard/focus, responsive và computed typography.

Một file chỉ nâng sang `REVIEWED` khi mọi hàm/nhánh liên quan có ghi chú hoặc test thực chất, không còn mục chưa đọc. Các lỗi/rủi ro mới nhận ID nối tiếp và quay lại nhóm phụ thuộc trước khi merge. Dùng log ngắn: **file + phạm vi dòng/hàm → nhận xét → ID phát hiện → test → commit**. Các helper/generated/test cũng phải phân loại giữ/xóa bằng caller/coverage, không chỉ tìm tên.

Lượt lập kế hoạch không nạp ESP, không thu phép đo mới, không gửi Telegram, không huấn luyện lại, không gọi dịch vụ để sửa dữ liệu đang dùng. Do đó chưa kết luận độ trễ thực, độ đúng HR trên cổ tay hoặc chất lượng model trên người mới.

Kế hoạch này là thứ tự công việc tiếp theo; không thay lịch sử thí nghiệm trong [nhật ký cũ](SYSTEM_COMPLETION_EXECUTION.md), [notebook13](ml/17-FINAL-ALL-DATA-REFIT.md) hay các khóa dữ liệu/model.

## 3. Kiểm chứng mới thực hiện trong lượt rà soát

| Kiểm tra | Kết quả | Ý nghĩa/giới hạn |
|---|---|---|
| Backend: `pytest -q --tb=short` tại `backend` | **183 đạt**, khoảng 22,98 giây | Có cảnh báo Starlette/anyio; không thay kiểm mạng và phần cứng thật |
| Frontend: `npm test` | **110 đạt**, khoảng 6,68 giây | Có cảnh báo cổng HMR `24678` bị dùng trong test Vite song song |
| Frontend: `npm run build` | **Đạt** | JS chính khoảng 696,42 kB, gzip 208,12 kB; có cảnh báo chunk >500 kB |
| AI: `pytest -q --tb=short` tại `ai` | **157 đạt, 2 lỗi**, khoảng 31,26 giây | Chưa thể bàn giao là toàn bộ test AI xanh |
| `scripts/check_sensor_drivers.py` | **94 ca driver đạt**, 76 ca HR cửa sổ đạt; 12 snapshot qua serializer/schema | Fake I2C/ADC/clock; benchmark nhiễu tổng hợp 0/2400 được nhận không chứng minh HR người thật |
| `scripts/check_firmware_protocol.py` | **39 test đạt** | Native C++: START/STOP/ACK/reconnect/schema; chưa phải ESP qua LAN |
| `scripts/check_edge_ai_integration.py` | **Đạt** | 13 ca nâng cấp edge AI, hybrid và 512 vector parity của model cũ; không phải pipeline shared32 mới |
| `scripts/check_measurement_quality.py` | **Lỗi** | Native assertion còn đòi schema1.2 trong khi serializer phát1.3; Python wrapper cũng còn assertion1.2 |
| `scripts/check_ppg_optimization.py` | **14 ca đạt** | AGC/kênh/SQI/motion trên dữ liệu tổng hợp, không phải accuracy người thật |
| `scripts/check_ppg_hybrid_driver.py` và `--tracker` | **Cả hai đạt** | Giữ RR làm nguồn HR chính, worker chỉ cung cấp chất lượng; fake transport/result |
| `scripts/check_ppg_acquisition.py` | **34 ca đạt** | FIFO/delayed batch/I2C giả lập |
| `.github/scripts/check-firmware-headers.py` | **Đạt** | Header compile theo các thứ tự include đã định |
| PlatformIO `esp32s3_network_check`, `esp32s3_serial_check` | **Cả hai build đạt** | Chỉ build; không upload. Bản serial: static RAM 118.644 B, flash ứng dụng 398.941 B; không phải peak RAM khi chạy |

Hai lỗi AI cần xử lý ở nhóm 1:

1. `ai/tests/test_ablation_study_v2.py:87`: dùng `np.array_equal` cho xác suất forest đa luồng. Kết quả in ra giống nhau vẫn có thể khác ở chữ số làm tròn. Cần đo max error/class mismatch, kiểm bất biến bằng bản suy luận deterministic và tách kiểm tolerance cho chạy song song; không đổi expected để che khác biệt có ý nghĩa.
2. `ai/tests/test_device_calibration.py:29` đi qua `scripts/train_device_calibration.py:342`, phụ thuộc `ai/data/collected/raw_captures.jsonl` không có tại đường dẫn đó. Raw gốc/import đã có ở vị trí khác; unit test cũ cần fixture độc lập, không lấy dữ liệu cá nhân local làm điều kiện chạy CI.

Lỗi độc lập ngoài pytest: `ai/edge_firmware/tests/native/measurement_quality_test.cpp:78` báo `version/score lost` do so schema1.2, còn `scripts/check_measurement_quality.py:35` cũng so1.2. Packet in trước lỗi có schema1.3 và scoreHR0,8. Cần đối chiếu chủ đích compatibility, cập nhật cả harness/native/wrapper và giữ kiểm score/count/TTL; không chỉ đổi chuỗi expected để bỏ qua hợp đồng. Đây là lệnh nằm trong Firmware build của CI.

Chưa chạy trong lượt này: toàn bộ CI remote, toàn bộ bốn env firmware, kiểm MQTT/E2E qua broker thật, browser visual/a11y, benchmark ESP và soak test. Kết quả 106 test ML mục tiêu ghi trước đây là một tập con; không thay kết quả full suite ở trên.

## 4. Kiến trúc hiện tại: phần nên giữ và khoảng trống

```text
PPG FIFO 50 Hz → dò RR chính → HrStabilityFilter → HR cho telemetry và AI
GSR 20 Hz ──────────────────────────────────────┤
IMU 50 Hz → vector, chuyển động ────────────────┤
                                               ├→ AI production 36 feature hiện tại
                                               └→ snapshot MQTT khoảng 1 Hz
MQTT → xác thực/sync/cursor → transaction DB → WS latest-only → FE live
                                      ├→ snapshot capture/gán nhãn/export
                                      ├→ Event/báo cáo
                                      └→ worker cảnh báo giáo viên/Telegram

Nghiên cứu riêng: projection shared 1 Hz → 32 feature → Extra Trees đã refit/export
                CHƯA thay bộ 36 feature đang chạy trong firmware
```

Những cơ chế đang tốt cần bảo vệ: kiểm ID/origin/nonce/lease; STARTED/STOPPED là ACK nghiệp vụ; cursor chống trùng; DB commit trước khi broadcast; WS có queue hữu hạn; worker mạng và PPG tách khỏi sensing; raw có JCS/hash/fsync; null khác 0; raw PPG không bị thay bằng HR tổng hợp; model/test lịch sử có khóa; phiên tự động chỉ ghi RECORDING sau ACK thật.

Raw waveform theo `/raw-batch` và `raw_captures.jsonl` đang dùng cho nghiên cứu **khác nhau**. File sau là snapshot tóm tắt khoảng 1 Hz, không chứa toàn bộ RED/IR/RR gốc. Backend đã có bộ nhận raw bền, nhưng firmware hiện vẫn báo `raw_recording_enabled=false` trong STOP summary. Không ghi là đã hoàn thành thu raw tần số cảm biến.

## 5. Danh mục phát hiện và ưu tiên

Quy ước: **P0** cần giải quyết trước thay pipeline/model hoặc phát hành; **P1** ảnh hưởng đúng dữ liệu, khả năng phản hồi hoặc thao tác; **P2** hoàn thiện/bảo trì. `Xác nhận` = thấy rõ trong code/kết quả lệnh; `Rủi ro` = có đường phát sinh nhưng chưa tái hiện tác động thực tế. Dòng tham chiếu là tại thời điểm rà; kiểm lại trước sửa.

| ID | Mức, bằng chứng | Vấn đề và hướng xử lý | Nhóm |
|---|---|---|---|
| T01 | P0, xác nhận | Full suite AI có 2 lỗi ở mục 3. Sửa fixture/tính deterministic đúng bản chất, không skip để xanh | 1 |
| T02 | P0, xác nhận | Native measurement-quality và Python wrapper còn đòi schema1.2, serializer đã phát1.3; Firmware CI chưa thể coi là xanh | 1 |
| M01 | P0, xác nhận | `processing/edge_ai_inference.h` vẫn 36 feature; final refit là 32 đầu vào +7 cờ thiếu =39 nội bộ. Chép riêng header model mới sẽ sai pipeline | 3 |
| M02 | P0, xác nhận | `backend/app/schemas/inference.py:11` chỉ cho `edge-features-v1`; thêm version shared phải đồng bộ firmware→BE→FE theo schema có phiên bản | 1,3 |
| M03 | P0, xác nhận | Bản final refit đã fit cả test cũ; không còn test độc lập cho artifact đó. Không gắn điểm test cũ cho model mới | 4 |
| H01 | P1, xác nhận đường xử lý | `hr_stability.h:79,128,156`: chờ 3/10/30 lần cập nhật; một số nhánh đặt `freshStable_=false`. `main.cpp:589–600` làm HR không được gửi như mẫu mới; cần đo độ phủ/recovery, không tăng cổng chặn | 2 |
| H02 | P1, xác nhận cấu trúc; tác động cần replay | `hr_stability.h:109–187`: P dự báo chỉ lưu khi nhận measurement, trong khi timestamp cập nhật trước nhánh reject. Kiểm covariance sau khoảng bị bỏ và độ trễ bám lại; streak kiểu uint8 cần kiểm tràn | 2 |
| H03 | P1, rủi ro | `board_config.h:75`, `main.cpp:532–565`: timeout I2C 50 ms lớn hơn loop mục tiêu 10 ms; hai bus riêng nhưng đọc tuần tự trên cùng vòng sensing. Một driver lỗi vẫn có thể làm chậm các kênh khác | 2 |
| H04 | P1, xác nhận | Driver đã có auto-exposure, worker phân tích RED/IR/motion và RR chính. Cần đo CPU/copy/queue trước khi bỏ hoặc tăng tính toán; không xây bộ dò thứ ba | 2 |
| B01 | P1, rủi ro độ trễ | `telemetry_service.py:12–55`, `database.py:19–21`: async handler gọi SQLAlchemy đồng bộ, SQLite busy timeout 5 s/FULL. DB contention có thể chặn event loop; đo rồi tách writer có thứ tự | 5 |
| B02 | P1, rủi ro đa thiết bị | `websocket_manager.py:17,61–68`: mỗi browser có queue latest-only 1 gói cho mọi thiết bị. Thiết bị gửi nhanh có thể thay gói thiết bị được chọn trước khi FE lọc | 5 |
| B03 | P1, xác nhận | `ai_report_service.py:17`: phân trang vẫn quét lịch sử Event của thiết bị để gom đợt. Chi phí tăng theo toàn bộ lịch sử, không chỉ 10 dòng trang hiện tại | 5 |
| B04 | P1, cần chuẩn hóa ownership | `api/v1/raw_data.py`: Session dependency được dùng trong worker `run_in_threadpool`; cần Session tạo/đóng cùng worker và kiểm giao dịch. Chưa có bằng chứng đang dùng đồng thời | 5 |
| C01 | P1, xác nhận | `devices.py:26`, `mqtt_runtime.py:176`, `mqtt_transport.cpp:254`: AI_RESET chưa có ACK thực thi/nonce/lease như control. API accepted và FE reset lạc quan chưa chứng minh ESP reset | 6 |
| C02 | P1, rủi ro | MQTT dùng hàng đợi hữu hạn chung: cần thử telemetry burst với ACK/state, reconnect/expiry; không để tối ưu live làm trễ lệnh hoặc đảo thứ tự phiên | 6 |
| C03 | P1, xác nhận | Logic tier/hysteresis hiện ở firmware, BE và FE. FE còn tự suy calibration/grace bằng số gói. Dễ khác nhau khi rơi gói/reset/chuyển model | 1,6,7 |
| C04 | P2, xác nhận đường lỗi | `main.py:lifespan`: worker cảnh báo đã start trước `await runtime.start()`, nhưng cleanup nằm sau lệnh start. Cần cleanup cả khi startup thất bại | 6 |
| F01 | P1, xác nhận | `useLiveTelemetry.ts:14`: tick 500 ms cập nhật hook làm Dashboard dựng lại dù chưa có gói mới. Cần profile rồi cô lập stale timer, chart và polling | 7 |
| F02 | P1, rủi ro | Dashboard giữ snapshot cảnh báo/session khi đổi device; phản hồi HTTP muộn có thể ghi đè phạm vi mới. Test A→B trong lúc API chậm, không chỉ abort request | 7 |
| F03 | P1, xác nhận | `telemetryStream.ts`/`PredictionPanel.tsx`: FE tính lại tiến độ theo gói và suy trạng thái; reset giữ che 3 gói. Nguồn trạng thái chuẩn cần từ firmware/backend có version | 7 |
| F04 | P2, xác nhận | Bundle FE lớn, App import Dashboard/TeacherMobile trực tiếp; styles còn nhiều size rời ngoài typography token. Lazy-load và thống nhất vai trò chữ, không đổi layout | 7 |
| D01 | P1, xác nhận | `DataLabelModal.tsx:59,61,104`: nhãn mặc định 0 và fallback REAL_P01. Có thể gán sai người/nhãn do thao tác, không phải thiếu dữ liệu | 8 |
| D02 | P1, xác nhận | `capture_runs.py:25`: HR no_contact không mở lượt mới, mất tiếp xúc kết lượt; capture có nhãn thiên về HR có tiếp xúc dù history vẫn giữ số đo GSR/IMU | 8 |
| D03 | P1, xác nhận | Một lượt có một nhãn; chưa có khoảng nhãn, nguồn nhãn/trạng thái chờ kiểm. `label_run` cần kiểm state hợp lệ ở API, không chỉ dựa UI | 8 |
| D04 | P2, xác nhận | Sidebar “Đối tượng (53)” là preset, không phải số người đã đo. `clearActiveCapture` là hàm rỗng. Một số chuỗi tiếng Việt trong raw schema/hook đã thành `?` | 7,8,9 |
| O01 | P1, khoảng trống triển khai | Artifact final/local và nhiều module mới chưa tracked. Cần đóng gói manifest/header đúng phiên bản, chứng minh fresh clone build được mà không commit dữ liệu người/secret | 1,3,9 |
| O02 | P1, cần kiểm môi trường thật | Compose health hiện kiểm process broker/HTTP backend; healthy chưa đồng nghĩa MQTT sync + DEVICE frame + WS browser hoạt động. Health readiness/E2E cần phân biệt | 6,9 |
| O03 | P2, ứng viên dọn | `mqtt_subscriber.py` không dùng trong main, chỉ còn test riêng. Luồng topic cũ không nên được đưa lại runtime. Chỉ xóa sau kiểm dependency và thay coverage cần thiết | 9 |

Không phải lỗi: IMU vẫn có nhiễu nhỏ khi đứng yên; gia tốc gồm trọng lực; HR/quality null khi chưa đo; 0% chất lượng không tự đồng nghĩa mất Wi-Fi; sample_count là số mẫu cảm biến trong cửa sổ chất lượng 8 giây, không phải số điểm chart 60 giây.

## 6. Hợp đồng dữ liệu cần khóa trước tối ưu

Tạo ma trận producer/consumer/test cho các trường dưới đây; chọn nguồn chuẩn, không để ba lớp tự đoán cùng một trạng thái.

| Nội dung | Quy tắc đích |
|---|---|
| Identity | device/origin/boot/session/connection tách biệt; đổi boot không nối vào timeline cũ |
| Thời gian | sensing/inference dùng monotonic; timestamp phiên khác boot; giờ báo cáo UTC/hiển thị local có `time_basis` rõ. Không trừ giờ máy tính cho boot timestamp |
| Sample | phân biệt raw FIFO, mẫu sau lọc, snapshot telemetry, feature bin và một lần inference. Counter không tăng vì gửi lại cache |
| HR | nguồn RR thật, HR sau Kalman và giá trị FE duy trì phải phân biệt; tuổi dựa lần đo thật, không refresh timestamp vì publish/lọc |
| Quality | sample_count/expected_count/score/reason cùng cửa sổ 8 giây đã hoàn tất. Quality là chỉ số kỹ thuật, không phải % độ chính xác y khoa |
| AI | model_version + feature_version + policy_version + inference ID/sequence + window start/end + thời điểm đánh giá + raw probability + kết quả policy tách nhau |
| Missing | null là thiếu; 0 vẫn là giá trị hợp lệ khi schema cho phép. NaN/Infinity chỉ nội bộ nếu hợp đồng quy định, không đi ra JSON |
| Dự đoán | model đánh giá stress theo nhãn nghiên cứu nhị phân; mức cảnh báo là policy đã version hóa, không tự gọi xác suất là mức nghiêm trọng lâm sàng |
| Reset/control | accepted/queued/sent/applied/failed khác nhau; applied phải có bằng chứng từ thiết bị, lệnh lặp không reset hai lần |
| Capture/label | mã người ổn định, label không tự lấy từ model, ngữ cảnh riêng với nhãn, dữ liệu không chắc lưu chờ thay vì ép về 0 |

Giữ tương thích payload 1.0–1.3 đang dùng. Nếu thêm lifecycle/window metadata phải có version/schema kiểm chặt và kiểm kích thước MQTT tối đa 4096 byte; không dùng `extra=allow` để nhận bừa trường mới. Không đổi toàn bộ /api/v1 thành v2 chỉ vì đổi model; chỉ version API khi thật sự phá hợp đồng.

## 7. Nhóm 1 — Khóa baseline, hợp đồng và kiểm thử

Nhánh dự kiến: **`fix/integration-contract-baseline`**. Ưu tiên trước các nhóm khác.

1. Lưu manifest code đang có, phiên bản thư viện, model/schema, tham số HR, hash raw/import/split và baseline test. Không gom mọi WIP vào một commit rồi không biết nguồn.
2. Sửa hai lỗi AI T01 và lỗi schema test T02: unit fixture nhỏ không chứa người thật; so deterministic/tolerance có kiểm class decision sát threshold; native quality kiểm đúng serializer hiện hành và giữ compatibility test riêng. Kiểm fresh clone không có dữ liệu local.
3. Tách test nghiên cứu cần dataset khỏi unit test bằng marker và bộ fixture có nghĩa; CI thường vẫn phải chạy hợp đồng/feature/parity. Không skip toàn module có bug.
4. Đóng ma trận mục 6, bao gồm ngưỡng model 0,44 khác ngưỡng tier hiện tại 0,8/0,9. Không âm thầm thay threshold khi đổi model.
5. Định nghĩa một manifest build/runtime cho version; xử lý header khai báo schema 1.2 trong khi serializer có luồng 1.3, giữ tương thích các client cũ.
6. Chuẩn bị tracing test/local, không gắn debug hoặc secret vào telemetry production.

File chính: `ai/tests/test_ablation_study_v2.py`, `test_device_calibration.py`, `scripts/train_device_calibration.py`, contracts AI/backend/FE, `board_config.h`, serializer và test schema.

**Nghiệm thu:** full suite AI/BE/FE xanh có log; fixture chạy trên máy sạch; cùng packet đi qua C++→Pydantic→TS không đổi nghĩa; dữ liệu/notebook/model lịch sử giữ hash. Commit tách `test: sửa baseline`, `docs/contracts: khóa nguồn trạng thái` trước khi đổi runtime.

## 8. Nhóm 2 — HR/Kalman nhạy hơn, ít mất mẫu, sensing không bị nghẽn

Nhánh: **`fix/firmware-hr-latency`**, sau baseline. Đây là sửa trên luồng RR hiện tại, không nghiên cứu bộ dò khác.

### 8.1 Đo để xác định tầng đang làm mất HR

Đối chiếu cùng timestamp: mẫu FIFO → contact → RR candidate → driver accepted → Kalman accepted → snapshot → MQTT → DB → FE. Log gọn các số count, age, reject reason, innovation, Q/R/P, generation, exposure transition. Không yêu cầu Trung lặp nhiều lượt khi chưa biết tầng lỗi.

Replay các trace đang có và dữ liệu tổng hợp chỉ để thử logic: nhịp đều 40–200, tăng/giảm theo ramp, bước chuyển vùng 60→100→140→80, bội/nửa nhịp, dao động RR, gap ngắn/dài, IMU nhúc nhích, ánh sáng, saturation, mất I2C, đổi LED và contact. Dữ liệu tổng hợp không tính thành bằng chứng accuracy trên người.

### 8.2 Sửa theo thứ tự, mỗi lần một nguyên nhân

1. Kiểm `dt`, covariance predict/correct và reject: P vẫn tiến triển hợp lý khi không nhận measurement; duplicate/cached RR không trở thành measurement mới. Kiểm timestamp lùi/rollover.
2. Thay streak 10/30 lần bằng bằng chứng theo thời gian và RR thực, có giới hạn phục hồi. Dùng continuity + chất lượng dạng sóng để phân biệt bội nhịp với tăng nhịp thật; không lấy prior 45–120 làm vùng đúng mặc định cho mọi người.
3. Giảm trễ do median + Kalman + EMA chồng nhau; đo từng tầng trước khi bỏ/đổi trọng số. Thử adaptive gain ở bước chuyển được xác nhận, không mở cổng cho một spike đơn.
4. Không vì một mẫu SQI yếu/nhúc nhích mà xóa anchor/cửa sổ ngay. Hạ độ tin cậy và giữ trạng thái ước lượng có tuổi; chỉ công nhận fresh khi có measurement hợp lệ. Mất contact/nguồn/I2C phải tách với một lần nhiễu.
5. Kiểm trường hợp `freshStable_=false` khiến main đặt HR=0 và hasTimestamp=false; biểu diễn thiếu/thời điểm thật đúng hợp đồng thay vì để FE che lỗi bằng nét đứt kéo dài hơn.
6. Counter saturating đủ rộng, không wrap; reset không làm mất metadata nguồn hoặc giữ prior quá hạn. Mỗi sự kiện reset có lý do.
7. I2C/retry có ngân sách theo vòng; Serial xử lý lượng byte hữu hạn mỗi tick; giảm log/copy dư; profiling worker PPG trước khi hạ tần số phân tích. Giữ RR chính và quality worker có trách nhiệm riêng.

File: `processing/hr_stability.h`, `ppg_beat_tracker.h`, `ppg_cycle_tracker.h`, `ppg_rate.h`, `ppg_exposure.h`, `sensors/MAX30102Sensor.cpp`, `ppg_hybrid_worker.cpp`, `main.cpp`, fake-wire/native tests. Không tối ưu lại thuật toán GSR/IMU ngoài sửa lỗi làm nghẽn/mất mẫu.

**Tiêu chí chọn bản sửa:** so cùng trace, cả MAE khi có reference, coverage HR fresh, time-to-first-HR, thời gian bắt lại sau nhiễu, false HR trên no-contact/noise và tracking lag. Đề xuất giảm p95 thời gian bắt lại ≥20% và coverage không giảm; không tăng false HR trên bộ regression. Đây là mục tiêu thử nghiệm, chưa là kết quả. Không đủ reference thì chỉ kết luận coverage/latency, không kết luận HR đã chính xác hơn.

**Rollback:** cờ build chọn baseline hoặc bản sửa Kalman; firmware/hash/tham số/log đi kèm. Giữ baseline đến khi bản sửa qua replay và ESP. Không đưa cả hai bộ vào production chạy nối tiếp.

## 9. Nhóm 3 — Nối đúng shared32 và model đã xuất vào ESP

Nhánh: **`feature/edge-shared-feature-runtime`**. Có thể viết extractor song song nhóm 2; chọn đầu vào triển khai cuối sau khi chốt HR version.

1. Port đúng `shared_projection.py`/`shared-stress-1hz-v1`: bin 1 giây đã hoàn tất, median quan sát thật; cửa sổ 60 giây, step 10 giây. Không đọc cache HR 100 lần để giả nhiều mẫu, không nội suy snapshot thành raw 50 Hz.
2. GSR giữ công thức `abs(log(raw/baseline))` và cách học baseline từ 5 bin dương đầu theo contract; reset đúng gap/người/phiên. Đây là chỉ số tương đối, không phải phép đổi ADC→µS. Kiểm cả khi bắt đầu lượt đã stress.
3. ACC: cùng đơn vị, trục/sign, gravity và thứ tự x/y/z; HR cùng missing/timestamp như data đã train. Không dùng gyro/RED/IR vào model mới khi dataset hiện không cung cấp chung; chúng vẫn phục vụ hiển thị/chẩn đoán HR.
4. 32 feature gọi vào imputer của **final refit**: median cuối +7 cờ thiếu →39 giá trị. Không lấy medians/33 input nội bộ của bản candidate cũ.
5. Import header có provenance từ `shared-stress-study-final-refit-v1`; hash model/recipe/schema/threshold có kiểm tự động. Artifact cá nhân ở local không tự thành dependency bắt buộc của CI.
6. Replay end-to-end: snapshot/giá trị cảm biến được chọn → bin → baseline → 32 feature →39 input → forest → probability → threshold/policy → serializer → BE→FE. So từng tầng, không chỉ so forest trên vector nhập tay.
7. Các nhánh `quiet-hand`, `repeated-impact`, baseline HR và HRV của production36 phải tách khỏi model mới, không để âm thầm sửa probability Extra Trees. Nếu giữ rule thì version policy riêng, hiển thị reason và đánh giá riêng tác động; không mang HR75 fallback vào shared32.
8. Đồng bộ schema metadata/FE parser. Cùng inference sequence không được báo là một dự đoán mới mỗi giây; window start/end phản ánh đúng cửa sổ đã dùng, cả khi payload có timestamp theo phiên còn evaluator dùng boot clock.

**Nghiệm thu:** feature numeric tolerance theo từng phép tính; 0 khác quyết định lớp trên corpus, missing/boundary/gap fixtures; mọi khác biệt float ở sát split được ghi rõ và giải quyết. Build host + ESP, đo extraction/inference/serialization riêng, stack/heap/static size. Chưa qua bước này thì không bật model32 làm mặc định.

Tốc độ 1,18 µs/vector và ~66,54 KiB đã đo trước là **host forest riêng**; không dùng làm tốc độ/RAM toàn pipeline ESP. 60 giây warm-up và bước 10 giây là thiết kế dữ liệu, không giảm được chỉ bằng tối ưu phép nhân/duyệt cây.

## 10. Nhóm 4 — Nâng chất lượng model trên dữ liệu đã chốt

Nhánh: **`feature/shared-model-performance-study`**. Viết notebook mới **14 trở đi** và module nghiên cứu mới; giữ notebook07–13 và recipe đã khóa để tái hiện.

### 10.1 Điều đã biết, không được quảng cáo quá mức

- Final artifact hiện có: `shared_stress_all15_wesad_refit_v1`, Extra Trees 64 cây/depth5/leaf10, threshold0,44; fit 3.854 cửa sổ từ 30 mã người (15 WESAD +15 thiết bị).
- Model production đang là `wesad_v1_plus_real_p01_hybrid30_70`, bộ36 feature và policy riêng.
- Phương án Extra Trees trước refit có test lịch sử Accuracy85,14%, stress-F1 79,34%, recall98,46%, FPR20,29%. Riêng THCS chỉ một cửa sổ stress và đã bỏ sót 1/1; không thể kết luận tốt toàn bộ cohort từ accuracy gộp.
- Tuned LR cũ Accuracy90,69%, stress-F1 84,66% trên protocol WESAD/36feature khác. Chưa thể xếp hơn/kém bằng hai cặp số này.
- Full refit đã học cả test lịch sử; phép đánh giá tiếp theo trên dữ liệu đang có phải ghi **hồi cứu**, không gọi là test chưa từng thấy.

### 10.2 Trình tự thí nghiệm có giới hạn, có thể dừng

1. Khóa manifest nguồn, nhãn011, dedupe, người/phiên/time range. Giữ connected-component nhóm người/phiên; không chia random các window chồng nhau. Không dùng mô hình để sửa nhãn nhằm tăng điểm.
2. Phân tích lỗi theo cohort/người, class, HR missing, baseline GSR, chuyển động và độ phủ. WESAD có 3.107 window trong khi THCS chỉ40; số window chồng nhau không tương đương số người độc lập.
3. So **cùng shared32/cùng folds/cùng preprocessing**: LR có cấu hình C10 cũ cùng dải nhỏ hợp lý, Extra Trees quanh cấu hình đang chọn, và các họ đã nghiên cứu nếu có bằng chứng đáng kiểm lại. Không mở tìm kiếm vô hạn hoặc đổi dataset để chọn số đẹp.
4. Mọi median/scaler/baseline có học tham số, class/person/cohort weight, lựa chọn feature, calibration và threshold phải fit trong inner train; outer group fold chỉ chấm. Transform causal tính trước phải chứng minh không dùng dữ liệu tương lai. Giữ bảng tham số và ngân sách trước khi chạy.
5. Nếu ít nhóm/positive khiến nested/group folds không khả thi, giảm số folds hoặc dùng grouped holdouts đã định nghĩa, công khai thiếu lớp; không fallback sang random-window CV. Báo uncertainty/bootstrap theo người/nhóm, không bootstrap window như độc lập.
6. Calibration chỉ nhận nếu Brier/reliability/ECE cải thiện cùng recall/FPR trên inner/outer validation phù hợp; không coi raw0,9 là “90% chắc đúng” khi chưa có bằng chứng. Threshold phân lớp khác policy cảnh báo giáo viên.
7. Chọn đa mục tiêu: stress-F1/recall, macro-F1/balanced accuracy, FPR, kết quả người/cohort, calibration, coverage, ESP latency/RAM/flash. Báo cả phương án không thắng; ưu tiên cải thiện miền thiết bị chứ không tăng điểm WESAD che lỗi THCS.
8. Chỉ fit bản cuối mới một lần sau khi khóa recipe/threshold. Nếu không có cải thiện đủ bằng chứng, giữ artifact hiện đã khóa và hoàn thiện integration; không yêu cầu Trung đi thu mới để che việc nghiên cứu chưa thắng.

### 10.3 Export nhanh mà không làm sai model

Ưu tiên evaluator C++ tĩnh cho forest hiện tại: không heap trong inference, mảng readonly, duyệt cây gọn; dùng đủ kiểu index/node; kiểm float32 quanh mọi split trước khi đổi precision. Đo full feature extraction trước: forest host đã nhanh, nút thắt có thể ở cửa sổ/lấy mẫu/mạng.

Không mặc định ép qua neural net/TFLM, distillation teacher–student hoặc int8: đó là thí nghiệm riêng chỉ làm khi profiling chỉ ra cần và số đo chất lượng/tài nguyên tốt hơn. Không lượng tử hóa threshold cây bằng cách làm tròn tùy tiện. Giữ script export chạy từ model/manifest có hash và parity sát ngưỡng phân lớp.

**Nghiệm thu:** notebook lưu từng cell/output; bảng so cùng protocol; nhãn/cửa sổ không leak; không ghi lại test cũ thành “độc lập”; mọi candidate có report provenance và giới hạn. Muốn khẳng định chất lượng ngoài người đã học cần đánh giá độc lập sau này, nhưng việc đó không chặn triển khai phần mềm hiện tại.

## 11. Nhóm 5 — Backend nhanh hơn, dữ liệu bền và báo cáo có giới hạn

Nhánh: **`fix/backend-live-storage-performance`**, sau hợp đồng và baseline.

1. Đo thời gian queue→validate→DB transaction→broadcast; số lần flush/commit, lock wait, event-loop lag, request sessions/report. So 1 và nhiều thiết bị, browser chậm và DB lớn.
2. Đưa DB work khỏi event loop bằng worker có ownership Session rõ; writer có hàng đợi hữu hạn và thứ tự theo scope. Không chạy mỗi gói qua worker tự do rồi đảo cursor. Tách freshness live có thể bỏ gói cũ khỏi persistence/control cần bền; nếu bỏ snapshot vì overload phải báo count/gap, không im lặng coi dữ liệu đủ.
3. Cân nhắc WAL + chính sách checkpoint sau kiểm phiên bản SQLite và volume thực tế. Giữ durability đã cam kết; không đổi FULL sang OFF/NORMAL chỉ để đẹp benchmark. WAL không giải quyết nhiều writer vô hạn hoặc Session dùng sai thread.
4. WS subscribe theo thiết bị hoặc coalesce có giới hạn theo device; không để một thiết bị thay mọi gói khác. Không để browser chậm chặn broadcast/ACK.
5. Reports: đo EXPLAIN/index; materialize episode/inference ledger hoặc truy vấn theo khoảng/cursor để không scan toàn bộ Event mỗi trang. Đảm bảo NORMAL/gap/reboot/schema/model đổi ngắt episode đúng như hiện tại. Test pagination với sự kiện mới xen vào và clear report.
6. Lịch sử phân biệt received_at với device window; lấy `reason_code`/metadata thật nếu có, không tự suy “AI giải thích” từ HR/GSR. Trường không có vẫn null. Định nghĩa thời lượng đợt cảnh báo khác cửa sổ inference.
7. Raw API: Session tạo/commit/đóng trong cùng worker; kiểm fsync/atomic rename/dedupe/crash giữa file và DB. Null-mask PPG cặp/IMU6 trục hiện đã được validator kiểm, cần giữ.
8. Capture export/import: stream phân trang theo cursor/hash thay vì gom mọi capture vào RAM. Tiến trình có thể tiếp tục, duplicate id cùng hash idempotent, khác hash báo conflict.
9. Retention/backup/restore: phân vùng history/event/raw theo chính sách rõ; không xóa snapshot đang được capture/report tham chiếu. Mô phỏng khôi phục DB+raw, không chỉ có file backup.

File: DB/models/migrations, `transactions.py`, `telemetry_service.py`, `mqtt_runtime.py`, `websocket_manager.py`, `ai_report_service.py`, raw/capture services/API. Bổ sung migration thật cho index/table mới, không trông đợi `create_all` sửa cột bảng cũ.

**Nghiệm thu:** DB khóa giả lập không đóng băng heartbeat; không cursor/state đảo; không ACK bền trước commit; pagination không nhân bản/bỏ báo cáo; crash/restore/dedupe giữ hash. Benchmark trước/sau cùng volume, không chỉ SQLite in-memory.

## 12. Nhóm 6 — Control, phiên, cảnh báo và quyền truy cập nhất quán

Nhánh: **`fix/device-control-alert-consistency`**.

1. AI_RESET có command ID, boot/connection scope, TTL/nonce phù hợp, ACK thực thi và trạng thái lỗi rõ. Chọn tái dùng control envelope hoặc envelope version mới tối thiểu; không reset tracker/backend ngay khi publish mới được queue.
2. FE chỉ báo đã reset sau ACK/metadata chứng minh generation/window mới. Timeout cho thử lại cùng command id; lệnh cũ không reset boot mới. Khi reset không xóa báo cáo/dữ liệu nhãn đã có.
3. Chốt nguồn authoritative cho lifecycle/calibration/window/sequence/tier; firmware tính model, policy có version; backend đối chiếu và giữ timeline bền; FE trình bày. Không để FE tự nâng/hạ mức bằng logic khác.
4. START/STOP/ACK/sync giữ semantics hiện có; thử Stop thay Start, ACK muộn, restart BE/broker, reconnect, hết lease. Phân biệt kết nối browser và phiên tự động backend; bấm Ngắt kết nối không giả là đã Stop ESP.
5. Queue ưu tiên control hoặc tách budget với live; retry/backoff hữu hạn, no backlog telemetry, không dùng PUBACK thay ACK thực thi. `is_live`/presence/broker-connected không thay frame DEVICE mới.
6. Cảnh báo giáo viên: giữ worker không chặn telemetry, xác nhận/gửi lại/snooze idempotent; persistence hoàn tất trước dispatch. Telegram timeout không biết đã giao phải UNKNOWN, tránh retry mù gửi trùng. Restart giữ lịch sử nhưng không tính thời gian tắt backend là HIGH liên tục.
7. Kiểm scope teacher device, PIN dùng một lần/hết hạn, revoke cookie/session, CSRF Origin, WS session hết hạn và khóa registry. Chỉ mở readiness/status được phép; không đưa token vào frontend hoặc URL.
8. Đảm bảo lifespan cleanup khi lỗi startup/shutdown/cancel; health tách alive, DB-ready, broker-connected, device-synced và telemetry-fresh. Không cần tất cả thiết bị online để web mở được.

File: `schemas/control.py`, session/control services, MQTT runtime, firmware protocol/transport, teacher security/alerts, FE alert/reset APIs. Test mạng dùng broker cô lập và Telegram mock; không gửi tin thật trong CI.

**Nghiệm thu:** một lệnh chỉ tác dụng một lần; không báo applied khi ESP chưa ACK; A→B không lộ cảnh báo người khác; revoke có hiệu lực theo hợp đồng; delivery status đúng khi crash/timeout. Không tự thêm tầng chờ HIGH hoặc siết HR để giảm false alert.

## 13. Nhóm 7 — FE mượt, đúng trạng thái, giữ thiết kế hiện tại

Nhánh: **`fix/frontend-live-ux-consistency`**. Áp dụng skill `ui-ux-pro-max` trong triển khai/review; không thay bằng template mới.

1. Thiết bị từ registry/history thật; nhớ thiết bị gần nhất còn hợp lệ. Một thiết bị chưa online vẫn chọn được. Không tạo người/thiết bị giả để lấp UI.
2. Rà state machine: idle→connecting→live→stale/error; disconnect hủy socket/timer/fetch đúng attempt. Retry tạo attempt mới, phản hồi attempt cũ không ghi đè. Không yêu cầu hard refresh lần mở đầu.
3. Đổi device/boot/session/model/schema phải xóa hoặc gắn scope rõ cho alert/session/reset/history đang chờ. API chậm, mất cookie, nhiều tab, tab ngủ và unmount không làm UI hiện dữ liệu sai người.
4. Giảm dựng lại toàn Dashboard do timer500ms: profile React, tách trạng thái tuổi/stale khỏi dữ liệu, memo charts/series theo frame; tránh fetch trùng lúc chưa xong. Poll endpoint theo nhu cầu tab/visible, không poll mọi session mỗi giây khi không cần.
5. Lazy-load Báo cáo AI/TeacherMobile/modal phù hợp; không trì hoãn socket/frame đầu vì tải trang phụ. Đo bundle và receipt-to-paint; không tăng animation chart gây trễ.
6. Bỏ giả lập state calibration/grace từ packet count khi đã có metadata authoritative; client cũ fallback được đánh dấu là ước lượng, không điều khiển backend/AI.
7. Biểu đồ: 60s, **6 ×10s**; cùng mốc thời gian trên bốn thẻ. OY vừa biến thiên, có min-span/hysteresis để không phóng nhiễu/ép đường thành sợi chỉ; acceleration có thể giữ ba lane và màu/style đã chốt. Không dịch/chia số liệu mà không ghi đơn vị/thang trong tooltip.
8. Khoảng trống dữ liệu không nối giả. Tạm tính HR tối đa15s chỉ trên FE, có nét đứt/age; không thêm vào count mẫu, capture, AI. Null vs0, chưa đo và offline có thông điệp đúng nhưng không thêm banner dư.
9. Đồng bộ PanelTitle/token font: caption12, body13, title14/600, value32, trạng thái20 theo typography hiện có; kiểm computed style vì CSS riêng/modal có thể ghi đè. Giá trị missing/đơn vị/cột trục căn hàng; không đổi toàn site về size khác tùy card.
10. Giữ sidebar150ms, animation chấm nhỏ theo chiều dọc, reduced-motion. Không tạo viền đen click vào chart. Input/button điều khiển vẫn có focus bàn phím phù hợp; không xóa toàn bộ focus để chiều hình thức.
11. Modal nhãn/điện thoại: focus trap, Escape/close, khôi phục focus, label/error liên kết, pending/success/error, chống submit lặp. Chỉ giữ điều khiển hiện có cần thiết.
12. Đo tại 1366×768, 1536×864, 1920×1080; 100/125/150% zoom; sidebar hai trạng thái; label tiếng Việt dài; mobile trang giáo viên. Desktop thường đủ một màn hình, khi zoom hoặc màn hình nhỏ cho cuộn khu vực phù hợp thay vì cắt mất nút.

File: `useLiveTelemetry`, `useDeviceSession`, `Dashboard`, `PredictionPanel`, `telemetryStream`, reports/alerts APIs, charts, typography/styles, App và modal. Test interaction thực trong browser bổ sung SSR/unit hiện có.

**Nghiệm thu:** first load/retry/reconnect không F5; không dữ liệu chéo scope; chart 7 mốc không đè nhau ở viewport mục tiêu; tiêu đề cùng vai trò cùng computed font; disabled/loading đúng; cảnh báo phụ lỗi không làm dừng telemetry.

## 14. Nhóm 8 — Thu dữ liệu và gán nhãn sạch, không làm sai tập train

Nhánh: **`fix/dataset-capture-label-integrity`**.

1. Một ô chọn/tìm/nhập mã người; danh sách từ các mã đã lưu, preset chỉ là gợi ý. Không tự sửa chuỗi lỗi thành REAL_P01. Sai định dạng hiển thị lỗi và giữ nội dung để người dùng sửa.
2. Không mặc định nhãn 0 cho lượt mới chưa được người dùng xác nhận. Có trạng thái chưa gán/chưa chắc/chờ kiểm; bỏ qua giữ lượt để xem lại, không giả là đã xóa.
3. Tách label nghiên cứu (binary), context (rest/active/stress task…), nguồn nhãn/phương pháp, người xác nhận, thời điểm và annotation revision. Không suy nhãn chỉ từ HR cao, model probability hoặc người có ASD.
4. Lưu khoảng nhãn start/end khi một lượt đổi trạng thái; giữ raw/snapshot nguyên, annotation riêng có provenance. Chia window theo khoảng và xử lý phần chuyển tiếp bằng quy tắc đã định; không gán toàn lượt hàng giờ một label cho tiện.
5. Thu snapshot không phụ thuộc model đã ra xác suất hay HR có mặt. No-contact ghi metadata, vẫn giữ GSR/IMU; tách phiên thu theo boot/session/thời gian, không vì HR mất một nhịp mà đóng hết dữ liệu.
6. State capture: OPEN→READY→LABELED/DISMISSED/PENDING_REVIEW có điều kiện API rõ. Nhãn cũ idempotent; sửa nhãn qua revision có lý do, không ghi đè mất lịch sử.
7. Export/import có hash, schema/unit/missing semantics, mã người/phiên/annotation revisions, timestamp monotonic và gap; export không mang tên, giới tính hoặc thông tin chẩn đoán mặc định. Kiểm số lượng samples/windows trùng giữa máy Trung/Tân.
8. Nếu hoàn thiện raw waveform: nối HTTP raw batching riêng từ observer FIFO50/50/20; có queue hữu hạn/drop ranges, stop-cutoff/summary/reconcile, upload không chặn sensing. Đây là hạng mục riêng có cost/RAM; **không phải điều kiện để port model snapshot1Hz hiện đã train**.
9. Dữ liệu mới không tự train/deploy. Qua audit/annotation review/group split/versioned recipe; không trộn window của cùng người vào test bằng mã khác.

**Nghiệm thu:** chọn lại người cũ/nhập người mới đúng; không có defaultlabel âm thầm; mất HR vẫn không mất GSR/IMU/history; nhãn đổi có revision; reimport idempotent; dữ liệu cũ đọc được hoặc migration có backup. Không tạo dữ liệu giả để test đủ số người trong sản phẩm.

## 15. Nhóm 9 — Dọn mã có bằng chứng, E2E và bàn giao

Nhánh: **`chore/system-release-verification`**, sau các nhóm thay runtime.

### 15.1 Dọn sạch nhưng không phá khả năng tái hiện

- Lập graph import/call/build/tests cho `mqtt_subscriber.py` và cấu hình/topic cũ; chỉ xóa module/test/dependency cũ sau chuyển coverage sang runtime đang dùng.
- Xóa hàm rỗng `clearActiveCapture` và caller dư sau chốt reset/capture semantics. Tìm duplicate tier/formula/formatter, CSS selector không dùng, env/endpoint chỉ còn khai báo.
- Thu gọn script/notebook generator thử nghiệm khi thực sự không còn caller/tài liệu/handoff cần nó; giữ code tham chiếu khoa học và frozen recipes. “Không vào firmware” chưa đủ để gọi thuật toán offline là ghost.
- Header model cũ chỉ bỏ khỏi bản production khi rollback/parity model mới đã đủ; historical artifact vẫn giữ ở vị trí nghiên cứu. Không nhúng nhiều model dự phòng nếu không có cơ chế lựa chọn có kiểm thử.
- Không xóa dataset gốc, bundle nhãn, split/manifest, raw trace đang dùng làm regression, secrets local hoặc file báo cáo người dùng tạo. File log/cache/build chỉ dọn theo danh sách rõ, không recursive delete trên đường dẫn tính toán chưa kiểm.
- Sửa chuỗi Việt bị mã hóa sai; chạy tìm conflict markers, secret scan và kiểm không track network_config.h/local registry/token/raw người thật. Không in file secret khi lập log.

### 15.2 Ma trận E2E tối thiểu

| Ca | Kiểm đồng thời |
|---|---|
| Mở web trước ESP | Catalog có thiết bị đã đăng ký; connect pending đúng; bật ESP sau nhận frame không hard refresh |
| ESP reboot/rút cắm USB | Boot/session mới đúng; không nối timestamp0 vào cửa sổ cũ; reconnect không coi cache là fresh |
| Wi-Fi/broker/backend restart | Sensing tiếp tục; bounded backoff; control resync; cookie/WS phục hồi; không xả telemetry cũ |
| Mất một cảm biến | Hai kênh còn lại vẫn cập nhật; lỗi/age/quality riêng; AI missing đúng contract, không fake0 |
| HR nhiễu/chuyển mức | Cùng trace so rawRR/Kalman/fresh/FEheld; không gán forecast vào model/DB |
| Reset đang mất mạng/đổi device | Lệnh không áp nhầm boot, không hiện reset thành công trước ACK, retry idempotent |
| Nhiều thiết bị + browser chậm | Không queue starvation, không số đo/session/alert chéo thiết bị |
| DB chậm/đầy/kill giữa commit | Không mất cursor âm thầm, không accepted bền trước ghi, khôi phục được |
| Capture/gán nhãn/import | Người/nhãn/interval đúng; không trùng/mất dữ liệu; tiếng Việt và bàn phím dùng được |
| AI alerts | Không đếm gói lặp thành inference mới; timeline/window/policy đúng; teacher scope/ACK/snooze/Telegram timeout đúng |
| Soak | 1 thiết bị ≥2 giờ và bài mô phỏng nhiều thiết bị; queue/memory/task không tăng vô hạn; đo p50/p95/p99 |

CI giữ **6 tên check** đang bảo vệ nhánh: Workflow policy, Backend tests, AI tests, Frontend build, Firmware build, Repository checks. Sửa HMR port collision trong test, chạy fresh clone Ubuntu/Windows phù hợp. Không sửa tên check, skip test lỗi hoặc dựa máy có raw local mới xanh.

**Bàn giao cuối:** manifest commit/firmware/model/data-version; changelog theo hành vi; test log+benchmark trước/sau; ma trận PASS/FAIL/NOT_RUN có bằng chứng; lệnh chạy máy Trung/Tân; rollback; PR base=dev. Main chỉ qua PR dev→main theo quy trình hiện có và chỉ khi Trung yêu cầu.

## 16. Ngân sách độ trễ và cách đo

Các số dưới đây là **mục tiêu kỹ thuật đề xuất**, chưa là số đo hiện tại hay cam kết đạt. Sau baseline có thể điều chỉnh có lý do trước khi chọn giải pháp; không đổi ngân sách sau để che regression.

| Tầng | Cách đo và mục tiêu ban đầu |
|---|---|
| Lấy mẫu | PPG/IMU/GSR nominal50/50/20 Hz; đo count/gap/p95/p99 từng kênh. Không giảm tốc cảm biến để tăng FPS web |
| Sensing | Loop mục tiêu10ms khi bình thường; lỗi một bus có time budget riêng, mục tiêu các kênh khỏe không gap >100ms do retry của kênh hỏng |
| HR | Đo TTFF/recovery/coverage trên cùng trace; tối ưu có relative improvement, không đặt HR giả để đạt100% coverage |
| Shared extractor + inference | Bước10s; mục tiêu p95 tổng CPU ≤20ms trên ESP, sensing vẫn đúng tốc. Báo WCET/peakstack/heap; không suy từ host |
| Telemetry | Khoảng1Hz như hiện tại. Timestamp tuổi mẫu thật; không tăng lên50Hz chỉ để chart mượt |
| BE | Queue+validate+persist+enqueueWS mục tiêu p95≤50ms, p99≤150ms ở tải đã định; DB contention/lỗi đo riêng |
| FE | Từ nhận frame→paint mục tiêu p95≤100ms tại laptop mục tiêu; không cộng tuổi lấy mẫu vào thời gian render |
| LAN | Từ publish ESP→paint mục tiêu p95≤300ms ở mạng riêng ổn định; cần đồng bộ clock/offset hoặc echo trace để đo, không trừ hai monotonic clock khác máy |
| Model output | 60s dữ liệu + bước10s tạo ra độ trễ quyết định theo thiết kế; thời gian tính nhanh không đồng nghĩa dự đoán mới mỗi gói1Hz |
| Control | Phân biệt thời gian gửi, nhận, thực thi, ACK và xác nhận backend. Mục tiêu apply/reset p95≤2s khi online; lease vẫn đúng đặc tả |

Tách CPU, queue wait, DB wait, network, render và tuổi dữ liệu. Benchmark cùng hardware/network/data; có warm-up, số lần chạy, sample size và thermal/throttle. Không tắt durability/auth/validation hoặc tăng hardcoded timeout để thắng benchmark.

## 17. Thứ tự triển khai, commit và điểm chốt

```text
G1 baseline + contracts
 ├─ G2 HR/Kalman ─────────┐
 ├─ G3 extractor/parity ──┼─ model runtime đã kiểm
 ├─ G4 study hồi cứu ─────┘  (nếu candidate mới tốt hơn, khóa recipe riêng)
 ├─ G5 BE performance ────┐
 ├─ G6 control/alerts ────┼─ G7 FE trạng thái/UX
 └─ G8 capture/label ─────┘
                       G9 E2E + cleanup + CI + PR dev
```

G7 có thể sửa performance/chart/typography độc lập sau G1; phần state/reset chờ G6. G8 dựa hợp đồng nhãn G1, không chờ thu thêm. Không để tìm model tốt hơn vô hạn làm chặn sửa lỗi FE/BE đã xác nhận.

Mỗi nhóm tối thiểu ba commit có ý nghĩa: test tái hiện/baseline → thay đổi runtime có phạm vi → docs/chứng cứ. Không commit cả model/data/UX/driver trong một cục. Trước merge dev cập nhật dev mới, chạy check đúng commit, review diff; không force-push branch cộng tác viên.

| Mốc chốt | Phải có trước khi chuyển |
|---|---|
| K1 | Baseline xanh, manifest và nguồn trạng thái thống nhất |
| K2 | HR không giảm coverage/tăng false HR trong replay; feature32 numeric parity end-to-end |
| K3 | Artifact/model/policy đúng version; BE/FE nhận cùng metadata; không đổi protocol âm thầm |
| K4 | Connect/reset/session/labels/alerts qua fault tests, không hard refresh hoặc dữ liệu chéo người |
| K5 | ESP benchmark + E2E/soak + CI commit cuối; còn hardware chưa thử ghi NOT_RUN, không gắn hoàn tất toàn hệ thống |

Trạng thái ban đầu của mọi nhóm triển khai: **CHƯA LÀM**. Các test ở mục3 là audit baseline, không đánh dấu các nhóm đã hoàn thành. Mỗi lần triển khai cập nhật bảng tiến độ với commit, file, lệnh, kết quả, giới hạn và bước tiếp theo.

## 18. Nguồn kỹ thuật đã đối chiếu

Nguồn tham khảo giải thích nguyên tắc; phát hiện trong kế hoạch đến từ code/test hiện tại, không suy diễn rằng thư viện tự gây lỗi.

- [FastAPI: async và tác vụ đồng bộ](https://fastapi.tiangolo.com/async/): kiểm I/O đồng bộ nằm trong async path, không cho rằng khai báo async đã tránh blocking.
- [SQLAlchemy: Session basics, thread/task ownership](https://docs.sqlalchemy.org/en/20/orm/session_basics.html): thiết kế worker với Session riêng theo đơn vị công việc.
- [SQLite WAL](https://www.sqlite.org/wal.html): đánh giá concurrency/checkpoint/durability và hạn chế filesystem trước khi đổi journal mode.
- [scikit-learn: tránh leakage](https://scikit-learn.org/stable/common_pitfalls.html), [grouped cross-validation](https://scikit-learn.org/stable/modules/cross_validation.html), [probability calibration](https://scikit-learn.org/stable/modules/calibration.html): preprocessing/selection trong fold, xác suất cần đánh giá riêng.
- [Espressif: ESP Timer](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/system/esp_timer.html): đo thời gian monotonic. Khi triển khai tra thêm API đúng SDK đang pin, không nâng framework chỉ vì tài liệu stable mới hơn.
- [MAX30102 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/max30102.pdf): FIFO, sampling, LED và saturation có giới hạn vật lý; cấu hình sáng hơn không chứng minh có sóng mạch tốt hơn.

**Việc bắt đầu khi Trung giao triển khai:** nhóm1; sau đó ưu tiên sửa đường mất HR/Kalman bằng replay và hoàn thiện shared32 parity. Không bắt đầu bằng đổi model/header production hoặc nới/siết ngưỡng ngẫu nhiên.
