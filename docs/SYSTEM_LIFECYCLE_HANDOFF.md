# Bàn giao vòng đời đo, cảnh báo và dữ liệu

**Cập nhật chọn model 03/12/2026:** mặc định nguồn đã chuyển sang LR `shared_lr_all15_wesad_v2`, firmware 0.5.3, ngưỡng lớp nhị phân 0,76. [Báo cáo so sánh và đồng bộ](ml/20-LR-EXTRATREES-SELECTION.md). Thêm scope model/feature/policy cho xác nhận cảnh báo; các logic vòng đời bên dưới giữ nguyên. Các số model Extra Trees/firmware 0.5.2 trong biên bản này là mốc trước khi chọn lại; xem biên bản mới để biết phần nào đã kiểm/nạp thực tế.

Ngày03/12/2026. Theo [kế hoạch](SYSTEM_LIFECYCLE_RECONCILIATION_PLAN.md) và [nhật ký](SYSTEM_LIFECYCLE_EXECUTION.md). Kết quả phần mềm và các việc cần thiết bị được ghi riêng; build thành công không đồng nghĩa đã nạp ESP hoặc tăng accuracy.

## Các hành vi đã nối lại

| Phần | Hành vi hiện tại |
|---|---|
| Đo | Chưa đeo không dự đoán. Tích lũy60s hoạt động; hở ngắn có ân hạn5200ms, hết hạn bắt đầu lần đo mới |
| HR | Giữ RR/Kalman và thông số đã chốt; TTL3s từ HR thật, allowance AI15s; nét đứt FE không trở thành dữ liệu train |
| Policy | NONE→Vừa80%/Cao90%; Vừa→NONE≤65%; Cao→Vừa≤85%/NONE≤65%. Giữ hysteresis theo mức trước |
| Điện thoại | Hai inference liên tiếp, cách nhau≥10s và cùng lần đo mới xác nhận Cao; gói lặp/UI timer không thay inference |
| Mất đo | Hủy bộ đếm cảnh báo chưa xác nhận. Giữ cảnh báo chưa ACK, không ghi người đeo đã bình thường |
| Reset | Chờ ESP thực thi và measurement mới. Không che ba gói rồi nối lại metadataHIGH cũ |
| Người đeo | Nhập/chọn mã trong biểu mẫu sau đo, không tự lấy người của lượt trước; lần đeo mới có gate hiệu chuẩn riêng. API đổi người có ACK vẫn giữ cho client tương thích |
| Nhãn | Không tự chọn nhãn từ AI; có nhãn toàn lượt hoặc theo khoảng, lưu revision/transaction và chống phản hồi lượt cũ |
| Báo cáo | Lưu tier/policy/lần đo đúng lúc dự đoán; không suy lại mức cảnh báo từ xác suất đã làm tròn |
| Raw | FIFO RED/IR50Hz, IMU50Hz, GSR20Hz; HTTP riêng với queue hữu hạn/retry và đối chiếu STOP |

Bản nhị phân nghiên cứu vẫn có ngưỡng0,44. Ví dụ xác suất47% thuộc lớp model1 nhưng trạng thái ứng dụng là Bình thường theo policy đã chốt. Không trình bày model nhị phân như đã học ba mức stress lâm sàng.

## Phiên bản và tương thích

- Firmware mới: **0.5.2-shared32-rr**; telemetry1.3, lifecycle3, policy`shared-alert-v2`.
- Model giữ **Extra Trees — shared_stress_all15_wesad_refit_v1**.32 feature shared,39 đầu vào nội bộ,64 cây/2.822 node.
- SHA256 artifact:`41ac57b18d37b5c2fbc7015604650b34167f8da2b530e5e13f26fea47d87cb90`.
- Source model, recipe, dataset khóa và notebook không được huấn luyện lại trong đợt này. Audit kiểm lại tính toàn vẹn/parity, không đưa ra accuracy mới.
- Backend/FE đọc cả lifecycle cũ và3. Chính sách hai inference/định danh lần đo đầy đủ cần firmware mới; không suy v3 từ tên bản cũ.
- AI_RESET1.0 giữ cho cùng người;1.1 bổ sung đổi người và ACK measurement. START/STOP và raw giữ contract1.0. DB vẫn schema5; boundary mới lưu OperationalRecord, không đổi bảng phá dữ liệu cũ.
- Intent đổi người có thời hạn lưu bền; lỗi gửi/hết hạn không giữ capture vô hạn sau restart. Chưa ACK không gán dữ liệu chuyển tiếp cho người mới; snapshot gốc vẫn trong history.
- Hợp đồng chi tiết: [MEASUREMENT_LIFECYCLE_V3.md](contracts/MEASUREMENT_LIFECYCLE_V3.md).

## Chạy trên máy Trung hoặc Tân

1. Mở Docker Desktop, laptop và ESP dùng LAN đã cấu hình. Sửa Wi-Fi trong `network_config.h` local khi cần; không gửi mật khẩu/token lên Git.
2. Chạy `npm run dev` ở root. Lệnh chuẩn bị credential local, cập nhật địa chỉ broker/backend phù hợp, bật dịch vụ/web. **Không nạp ESP**.
3. Khi cần đưa firmware/cấu hình mới lên ESP: cắm cáp truyền dữ liệu và chạy `npm run device:flash`. Chỉ làm sau khi backend hỗ trợ lifecycle3 đã chạy.
4. Mở localhost5173, chọn thiết bị có thật và Kết nối. Kết nối lại/F5 tiếp tục vòng đời trên ESP; không tự bắt lại60s nếu cùng lần đo còn hợp lệ.
5. Đo lại cùng người dùng nút đo lại cửa sổ, chờ ACK. Kết thúc đeo và hết ân hạn mở gán nhãn; chọn/nhập mã người sau đo. Nút Gán nhãn mở lại lượt lưu. Gán nhãn không reset người đang đeo. [Gate60s và ranh giới lượt](integration/POST_CALIBRATION_CAPTURE.md).

API browser vẫn loopback8002; HTTP raw dùng IP LAN laptop:8003, MQTT:1883 trong ngoại lệ LAN phát triển riêng. `local_dev.py` đồng bộ token HTTP của DEVICE vào header ignored. Sau thay cấu hình cần nạp lại; không dùng token operator trên ESP. Ngoài LAN riêng dùng TLS/CA. Không mở toàn bộ tường lửa.

Live và raw độc lập: ngắt theo dõi trên web không Stop phiên thiết bị. Raw queue chỉ4 batch, không có flash dự phòng; mất mạng dài/reboot có thể mất mẫu và sẽ báo thiếu. START mới bị chặn nếu queue phiên cũ chưa giao, tránh gán nhầm dữ liệu. Summary STOP không được sửa khi retry.

## Mã chính và quyết định dọn luồng cũ

| Mã | Trách nhiệm/giữ lại |
|---|---|
| `processing/ai_result.h`, `alert_policy.h` | Kết quả chung và bảng ngưỡng, không include trọng số model36 chỉ để lấy enum |
| `processing/shared_edge_ai.h` | Vòng đời/cửa sổ/tier; công thức feature/trọng số giữ nguyên |
| `main.cpp` | Sensing là chủ sở hữu reset; snapshot mới trước ACK; hook raw từ mẫu thật |
| `communication/session_protocol.*` | Serializer lifecycle3, lệnh/chống lặp/ACK và STOP summary bất biến |
| `communication/raw_recorder.h`, `raw_transport.*`, `raw_serializer.cpp` | Buffer cố định, HTTP task riêng, null/drop/count/cutoff có thể đối chiếu |
| `schemas/inference.py`, `ingestion.py`, `control.py` | Kiểm quan hệ metadata và tương thích; không thêm ngưỡng chất lượng làm khó HR |
| `teacher_alert_service.py` | Continuity theo đồng hồ monotonic, hai inference, lưu trước gửi, ACK/snooze |
| `measurement_operations.py`, `capture_runs.py` | Binding người/lần đo có transaction; giữ lịch sử trong khoảng chờ ACK |
| `PredictionPanel`, `telemetryStream`, `heartRateDisplay` | Timer không tăng ngược, rào measurement cũ, forecast tuổi thật |
| `TeacherMobile`, `AiReports` | Poll không chồng/sai thiết bị, UNKNOWN đúng nghĩa, báo cáo dùng tier đã lưu |
| `WearerDialog`, `DataLabelModal`, `useDatasetCapture` | Đổi người riêng với nhãn; reset form theo capture, tải detail một lần |

Đã bỏ impact/model36 khỏi đường shared32. **Giữ** profile rollback`esp32s3_legacy_model`, adapter packet lịch sử, worker SQI RED/IR/motion và scripts nghiên cứu có caller/test. Chúng có mục đích rõ, không phải ghost. Không xóa dataset/raw/notebook/ảnh cá nhân chỉ để working tree trống. Không tự đặt retention xóa dữ liệu nghiên cứu: archive sau backup và xác nhận của chủ dữ liệu; file đã gán nhãn phải giữ lineage/hash/revision.

## Kiểm thử và giới hạn nghiệm thu

Chạy lại trọn bộ:

```powershell
.\.venv\Scripts\python.exe scripts/verify_lifecycle_release.py
```

Lệnh không flash hoặc gửi Telegram thật. Log/result local tại`backend/storage/local/lifecycle-release/`; bộ fixture synthetic/native được commit, dữ liệu người thật/secret không nằm trong log bàn giao.

Vòng chốt: **24/24 nhóm kiểm đạt**, gồm213 backend,163 AI,126 frontend,3 launcher và build6 profile. Bản clone không có credential/dataset local kiểm backend213 và AI163 đạt. [Kết quả JSON](verification/lifecycle-release-20261203.json) lưu hash source theo LF để đối chiếu giữa Windows/Linux. CI của commit đẩy lên PR phải xem riêng, không lấy kết quả local thay CI.

Build local mặc định chiếm150.564B static RAM và1.159.497B flash app/1.310.720B; bản CI không credential chiếm150.100B/1.084.897B. Đây là số linker, chưa gồm peak heap/task stack thực. Không bật thêm thư viện hoặc đổi partition để che thiếu headroom; cần đo trên ESP trước khi nghiệm thu tài nguyên.

- Native C++ kiểm60s/5s/15s, reset/lặp/nonce, biên ngưỡng, serializer→Pydantic→TS. HTTP raw fixture kiểm cả nhận bền, Stop và đối chiếu.
- BE/FE kiểm scope người/lần đo, nhãn khoảng/rollback/retry, hai inference, grace/UNKNOWN, modal đổi lượt và stale response. API/mô phỏng không thay kiểm thị giác.
- Broker Mosquitto thật nhưng client native/synthetic: xác thực/ACL, Start→ACK→DB→WS, restart broker/backend, Stop; không gọi là ESP thật.
- Build sáu profile; có mạng/không mạng/model rollback. Source hợp lệ và binary fit flash không chứng minh headroom task/heap trên board.
- Bài tải tăng tốc21.600 gói,3 thiết bị, timeline7.200s/196,172s thực; p95 DB→WS11,018ms, p9918,3ms, queue tối đa1, backup/restore integrity`ok`. Không phải soak2 giờ thực hoặc latency ESP→paint.
- Hardware mới **NOT_RUN**: Windows hiện không có cổng Serial; chưa nạp0.5.2, chưa thử cổ tay/cử động/raw drain/độ nóng/heap/stack và soak vật lý. Bằng chứng soak cũ lỗi sau42m37,5s vẫn là FAIL lịch sử, không đổi thành PASS.
- Visual browser **NOT_RUN**: công cụ báo`No browser is available`. DOM/build đã kiểm nhưng chưa xác nhận bố cục/paint trên browser thực.
- Telegram thật **NOT_RUN**: test chỉ dùng transport giả lập/đích cô lập. Không gửi tự động cho giáo viên trong đợt kiểm này.

Phần mềm được đóng gói để review và kiểm trên board. Để nghiệm thu toàn hệ thống, còn cần cổng ESP, kiểm trên thiết bị và thị giác; không đánh dấu những phần đó hoàn tất chỉ vì CI xanh.
