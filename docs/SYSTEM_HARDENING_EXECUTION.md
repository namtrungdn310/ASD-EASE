# Nhật ký triển khai hoàn thiện hệ thống

Ngày bắt đầu: **03/12/2026**. Theo [kế hoạch](SYSTEM_HARDENING_PLAN.md), Trung đã yêu cầu tự tiếp tục qua các nhóm, không dừng xin xác nhận từng nhóm.

Giữ working tree cũ; nhánh triển khai `feature/system-hardening`. Baseline hash và diff nằm local ở `backend/storage/local/hardening-baseline-20261203/`, không chứa dữ liệu raw trong bản diff và không đưa credential vào tài liệu. Không push/merge/nạp ESP trong quá trình kiểm phần mềm nếu chưa đến mốc tương ứng.

| Nhóm | Trạng thái | Bằng chứng |
|---|---|---|
| 1. Baseline và hợp đồng | ĐÃ KIỂM | AI163 test; quality40 ca/6 packet; 45 file lịch sử và7 notebook được đối chiếu, xem lưu ý về2 file runtime bên dưới |
| 2. HR/Kalman | ĐÃ TRIỂN KHAI, ĐO NGẮN TRÊN ESP | Giữ RR, sửa covariance/recovery; 9 mức tổng hợp recovery xấu nhất13s so với45s baseline; lượt cổ tay63 gói có46 gói HR, chưa có mốc nhịp tham chiếu |
| 3. Shared32 trên firmware | ĐÃ NẠP, CÒN NGHIỆM THU DÀI HẠN | 815 cửa sổ/25 nhóm:0 class mismatch; sai số feature tối đa1,14e-13. ESP chạy0.5.0-shared32-rr, suy luận10s; thời gian update max quan sát3,243ms |
| 4. Đánh giá hiệu năng model | ĐÃ CHẠY NGHIÊN CỨU | Notebook14 chạy từng cell, 6 cấu hình nested/group CV; chưa có candidate tốt đồng đều các cohort; giữ artifact khóa |
| 5. Backend/DB/WS/report | ĐÃ KIỂM PHẦN MỀM | DB worker riêng; Start/Stop cũng offload; queue lọc device; report index/sequence tăng dần; backup/restore SQLite đóng handle đúng trên Windows |
| 6. Control/cảnh báo/quyền | ĐÃ KIỂM, ACK ESP ĐẠT | AI_RESET nonce/lease/APPLIED thật; retry không reset hai lần; lifecycle/tier từ firmware; quyền/PIN/revoke và fault tests đạt; không gửi Telegram thật trong kiểm thử |
| 7. FE/UX | ĐÃ KIỂM PHẦN MỀM | Lazy chunks; scope/poll/modal; main JS213,87kB. Sửa FE lọc mất báo cáo shared32 và sai hợp đồng history. Chưa có browser runtime để đo paint/computed layout |
| 8. Capture/nhãn | ĐÃ KIỂM PHẦN MỀM | Không defaultlabel/người giả; giữ snapshot khi thiếu HR; revision/interval/JCS v2; sửa summary theo revision, mã đợt và bỏ tên file xuất giả |
| 9. Cleanup/E2E/CI | ĐANG CHỐT | MQTT simulator/native qua broker thật đạt; soak tổng hợp21.600 gói đạt; build6 profile đạt; bản sao sạch đạt BE192/AI163/FE115; soak ESP dừng sớm FAIL gap17,407s, CI remote chưa chạy |

## Nguyên tắc nghiệm thu

PASS phần mềm không thay PASS trên ESP. Không tăng % chất lượng, giả HR hoặc tăng TTL để che mất số đo. Không thay dữ liệu/model/notebook07–13 đã khóa. Biểu đồ live 60s, 6 khoảng10s. Model mới chỉ bật sau khi đủ parity toàn pipeline và build/tài nguyên phù hợp.

## Bản đang chạy và cách dùng

- ESP32-S3 Super Mini, MAC đã kiểm bằng esptool, flash4MB/PSRAM2MB; không suy từ tên board build. Giữ pin và cấu hình cảm biến đã chốt.
- Firmware **0.5.0-shared32-rr**, model **shared_stress_all15_wesad_refit_v1**. SHA256 artifact gốc `41ac57b18d37b5c2fbc7015604650b34167f8da2b530e5e13f26fea47d87cb90`; đầu vào32 feature, imputer sinh thêm7 cờ thiếu, forest39 đầu vào nội bộ/64 cây/2822 node.
- Profile mặc định `esp32s3_supermini` đã chọn shared32 sau khi native parity, tài nguyên và lượt đo ESP đạt. `esp32s3_shared` là alias phục vụ nghiệm thu. `esp32s3_legacy_model` là rollback hybrid36 có chủ đích; không có tự chuyển model theo xác suất.
- Chạy hằng ngày: mở Docker Desktop, ESP và laptop cùng LAN đã cấu hình, `npm run dev`, chọn thiết bị rồi **Kết nối** trên web. Không tự flash trong `npm run dev`; sau sửa cấu hình/firmware mới dùng `npm run device:flash` với cáp truyền dữ liệu.
- Cửa sổ AI60s, bước10s; chart60s chia6×10s. Telemetry khoảng1Hz; số mẫu chất lượng thuộc cửa sổ8s, không phải số điểm chart hoặc số nhịp RR.
- Đổi người thu cần mã người đúng và reset cửa sổ AI có ACK; không lấy tên, giới tính/ASD làm feature. Mã cũ dành đúng người cũ; không ép số bắt đầu của mã mới.

## Bằng chứng trên ESP thật

File nằm local `backend/storage/local/live-hardening/`, không đưa raw/cookie vào Git.

| Lượt | Kết quả | Giới hạn |
|---|---|---|
| Sau nạp/cấp Wi-Fi,80,98s |78 gói DEVICE, GSR/IMU78, HR11; sequence0→2; AI_RESET **APPLIED**; thời gian update max2.870µs | Có reset và warm-up trong lượt, không dùng để đánh giá accuracy |
| Cổ tay Trung xác nhận,65,16s |63 gói, HR46, GSR/IMU63; sequence2→8 |46 gói có giá trị HR không phải46 nhịp độc lập; Serial lượt này bị chiếm bởi kiểm trước nên không có timing từ lượt này |
| Theo dõi trên bàn,26,14s |23 gói; khoảng cách nhận lớn nhất1,078s; count thực quan sát PPG50,104/IMU50,104/GSR20,026Hz; thời gian update max3.243µs; loop gap max15ms; heap min67.704B | HR0 khi không đo là đúng; rate tính từ chênh counter/thời gian host Serial, lượt ngắn; không phải publish→paint latency |
| Soak ESP thật, dừng sớm |2.534 gói/2.557,50s; p95 gap1,062s, p99 gap1,166s; max17,407s | **FAIL** tiêu chí gap≤5s, chưa đủ2h. Có tự nối lại; không nới tiêu chí. RSSI khoảng−80dBm là quan sát, chưa đủ quy nguyên nhân |
| Sau rebuild backend cuối,75,67s |73 gói DEVICE, GSR/IMU73; reset APPLIED; max gap1,172s; PPG/IMU50,05Hz, GSR20,00Hz; heap min67.704B, loop gap15ms, không lỗi Serial | Trên bàn nên HR0; max AI update3.243µs là counter lũy kế; không thay kiểm2h hoặc browser paint |

Thời gian update dùng đồng hồ monotonic quanh lời gọi AI, gồm cả lúc bị task khác ngắt; không phải CPU thuần. `stackWater` của `uxTaskGetStackHighWaterMark` trong SDK đang pin là **byte**, đã đọc header SDK; không nhân4 theo FreeRTOS thông thường. Chưa đo được frame→paint, publish→paint hoặc accuracy HR đồng thời với mốc tham chiếu.

## Model và lịch sử khoa học

Notebook14 đã chạy lần lượt8 code cell,6 cấu hình nested/group CV với preprocess/threshold chỉ học trong fold. Bản v2 sửa cách tính Brier từ probability OOF; v1 giữ local để truy vết. LogisticC10 đạt điểm gộp cao nhất trong nghiên cứu này nhưng chưa tốt đồng đều cohort, mọi candidate đều bỏ sót window stress THCS duy nhất ở lượt đó. Giữ artifact đã khóa, **không tuyên bố đã chứng minh model tốt nhất trên người mới**. Xem [báo cáo](ml/18-SYSTEM-HARDENING-STUDY.md).

Artifact final đã fit cả test lịch sử theo quyết định trước đây. Không dùng điểm test cũ làm accuracy độc lập của artifact đã refit; không mở test rồi tune để làm đẹp số.

`audit_final_refit.py` là audit lịch sử trước hardening, vốn khóa cả2 file runtime. Nó sẽ phát hiện đúng việc `hr_stability.h` và `edge_ai_inference.h` đã đổi. **Không nới/xóa khóa này.** Hai bản byte gốc được giữ tại `ai/reference/firmware-before-hardening-20261203/` với `.gitattributes -text`. Audit phát hành mới:

```powershell
.\.venv\Scripts\python.exe scripts/audit_hardening_release.py
```

Đã đạt:45 file frozen được đối chiếu (43 ở vị trí cũ +2 bản tham chiếu đúng hash),7 notebook07–13 còn nguyên, model/refit lock không đổi. Audit mới ghi rõ `production_changed=true`, không viết lại báo cáo lịch sử thành “production chưa thay”. Baseline working-tree manifest456 file không tự chứng minh hash7 notebook; hash notebook được audit theo hồ sơ nghiên cứu riêng.

## Những thay đổi đáng chú ý ngoài danh mục ban đầu

- FE từng loại mọi báo cáo có `inference_count` khác null; đã nhận count nguyên hợp lệ và giữ đếm inference khác đếm gói. History nhận cửa sổ shared32 có metadata, quy đổi boot→epoch phiên, lấy khoảng `[start,end)`; context cũ vẫn được phân biệt.
- Start/Stop tạo/đóng Session trong worker sở hữu, không giữ SQLite busy wait trên ASGI. GET sessions lọc `device_id`, limit mặc định100/tối đa500, offset; FE chỉ poll thiết bị đang xem.
- Ghi trạng thái gửi cảnh báo và reset ACK không chặn live. Tràn queue làm đứt continuity, không coi là HIGH liên tục. Nếu không lưu được ý định gửi thì không gửi; UNKNOWN khác FAILED khi không biết bên ngoài đã nhận hay chưa.
- Import snapshot có hash vẫn phải kiểm miền số HR/ADC/quality. Raw API kiểm PPG nguyên18bit, ADC12bit, rate nguyên1..1000, IMU g±2/°s±250 đúng profile v1; null cặp/6 trục giữ vị trí.
- Capture summary dùng subject/nhãn revision mới nhất; interval trộn nhãn không bị hiển thị thành nhãn ban đầu. UI dùng đúng batch_number đã lưu. Nhãn mới ghi vào backend history, không trả tên CSV/JSONL giả như đã tạo file.
- Tailwind chỉ quét `frontend/src` và `index.html`; CSS build ở workspace/bản sao sạch cùng hash,57,31kB thay vì phình theo file phụ trong thư mục build.

## Kiểm phần mềm và giới hạn phát hành

- Full AI163, BE192, FE115 đạt cả workspace và bản sao sạch cuối `source-verification-1796236984336984000`. Backend pytest chỉ thu `tests`, không quét các bản sao/log trong storage. Cảnh báo hiện có từ Starlette/Matplotlib, không phải test lỗi.
- Header compile4 thứ tự; native protocol41 ca; quality40 ca/6 packet; sensor94/HR-window76/12 snapshot; edge AI13 ca +hybrid +512 parity; replay815 cửa sổ +shared runtime đạt.
- Build6 profile đạt: supermini/network/serial/hr_tracker/shared_check/legacy_model. Bản sao sạch không `network_config.h` đã build supermini/network/serial đạt. Native harness cần ArduinoJson từ bước PlatformIO trước; lần chạy sai thứ tự đã dừng rõ, không bỏ qua.
- Soak **tổng hợp chạy nhanh**,3 thiết bị/21.600 gói tương đương7200s timeline, wall199,17s; persist+validate+enqueueWS p50=7,24ms/p95=13,61ms/p99=18,91ms; queue tối đa1; backup/restore integrity OK. Đây **không phải**2h thời gian thật.
- Xóa subscriber/topic cũ,18 test riêng luồng đã bỏ và dependency aiomqtt; thay bằng fault tests trên pipeline thật. Không giảm test để che lỗi. Giữ offline extractor, notebook/recipe/dữ liệu/model lịch sử có caller.
- Browser runtime của phiên Codex không khả dụng: SSR/SVG/hook tests đạt, **visual/computed layout/paint latency NOT_RUN**. Chưa có GitHub Actions remote hay commit phát hành; chưa được gọi là K5 hoàn tất.
- Raw waveform FIFO qua firmware HTTP batching vẫn là hạng mục riêng, `raw_recording_enabled=false` giữ đúng; snapshot có nhãn không được gọi là raw RED/IR đầy đủ.
- Không khẳng định đã kiểm thủ công mọi dòng59.618 dòng của inventory. Đã rà và kiểm các luồng được ghi ở đây; nghiên cứu/generated/test được kiểm bằng provenance/parity/contract phù hợp.

## Chốt triển khai và phần còn thiếu

- MQTT Python/native và HTTP mock đã kiểm lại trên source cuối, đều đạt. Backend Docker đã rebuild; hash async worker/telemetry/capture khớp workspace. Không nạp lại ESP khi chỉ rebuild backend.
- Worker DB nay được join cả khi coroutine bị hủy lặp; tránh transaction/handle còn sống sau engine.dispose. Có test cancellation thực chất, full BE đạt192.
- Soak ESP dừng ngay khi đã biết không đạt gap5s; `device-endurance.json` ghi FAIL, `minimum_duration_reached=false`, mốc gap18:07:20,816UTC. Raw WS checker cũ chạy lâu đã dừng, không lấy lượt đó làm PASS2h.
- 23 script offline trong CI chạy đạt; native header/protocol/quality/parity cũng đạt. Build6 env và bản sao sạch đã có log riêng, không giả là GitHub Actions remote.
- Chưa đủ bằng chứng K5: soak ESP2h, browser paint/visual, fault bus thực, Telegram thật và CI commit cuối. Xem [bàn giao](SYSTEM_HARDENING_HANDOFF.md).
- Đã push nhánh `feature/system-hardening`, mở PR nháp[#25](https://github.com/namtrungdn310/ASD-EASE/pull/25) vào dev, chưa merge. Source clone Git `70eba63` có618 file, không khác nội dung đã kiểm; notebook07–14 giữ byte. GitHub Actions chưa có check ở lúc cập nhật; đang theo dõi riêng, không gán PASS.
- Clone Git thật chạy lại BE192/AI163/FE115, npm ci và build đều đạt. Source app/firmware không đổi sau lượt này; commit tiếp theo chỉ cập nhật tài liệu.
- Kiểm trang trạng thái chính thức GitHub lúc01:57 ngày03/12/2026 giờ Việt Nam: sự cố[#121bhnw0ptrb](https://www.githubstatus.com/incidents/121bhnw0ptrb) đang điều tra, Actions `major_outage`, workflow có thể chậm. Repo Actions enabled/CI active, không có skip annotation; PR chưa có run/check. Không sửa trigger, tắt bảo vệ nhánh hoặc ghi CI xanh để né sự cố dịch vụ.
