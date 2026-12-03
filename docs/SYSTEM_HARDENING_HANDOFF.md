# Bàn giao bản hardening

**Mốc sau hardening:** [so sánh LR/Extra Trees ngày03/12/2026](ml/20-LR-EXTRATREES-SELECTION.md) đã chọn LR `shared_lr_all15_wesad_v2`, firmware nguồn0.5.3. Giữ lifecycle3/policy đã hoàn thiện ở PR25. Model/phiên bản và tình trạng Actions ghi dưới đây là lịch sử của mốc hardening, không thay biên bản kiểm tra đợt chọn model.

Ngày 03/12/2026. Nhánh `feature/system-hardening`; gốc `843f743` trên dev. Xem [nhật ký và bằng chứng](SYSTEM_HARDENING_EXECUTION.md), [kế hoạch đã duyệt](SYSTEM_HARDENING_PLAN.md).

PR nháp: [#25](https://github.com/namtrungdn310/ASD-EASE/pull/25), base `dev`. Đã push các nhóm commit; chưa merge. GitHub Actions chưa trả check ở lúc cập nhật này; không dùng kết quả local thay CI remote. Lúc01:57 ngày03/12/2026 (giờ Việt Nam), [trang trạng thái GitHub](https://www.githubstatus.com/incidents/121bhnw0ptrb) báo sự cố Actions/Webhooks, Actions `major_outage`, một số workflow bị trì hoãn. API repo xác nhận Actions enabled và workflow CI active; PR chưa có run/check. Sự cố dịch vụ là giới hạn bên ngoài; chưa có log CI để kết luận build remote đạt hay lỗi.

## Bản đang dùng

- ESP: `0.5.0-shared32-rr`, giữ bộ dò RR chính và cấu hình cảm biến hiện có.
- AI: Extra Trees `shared_stress_all15_wesad_refit_v1`, 32 feature dùng chung, 39 đầu vào nội bộ sau xử lý thiếu; cửa sổ 60 giây, suy luận mỗi 10 giây. Ngưỡng lớp 0,44 khác ngưỡng policy cảnh báo 0,8/0,9.
- Đường dữ liệu: cảm biến → ESP/AI → Wi-Fi → MQTT → backend/DB → WebSocket → Dashboard. USB chỉ nạp và chẩn đoán.
- Biểu đồ giữ 60 giây, 6 khoảng × 10 giây. Mẫu chất lượng thuộc cửa sổ 8 giây của cảm biến; không đếm telemetry thành mẫu FIFO.

## Các phần đã đổi

| Phần | Kết quả |
|---|---|
| HR/Kalman | Sửa covariance, timestamp, counter và phục hồi sau nhiễu trên nguồn RR cũ; không ép HR về nhịp mặc định, không kéo dài TTL để che số thiếu |
| Feature/model | Port cùng phép tiền xử lý của bộ dữ liệu đã chốt; parity 815 cửa sổ không khác lớp; có profile rollback riêng |
| Backend | Ghi DB trong worker sở hữu transaction, chờ worker đóng khi hủy; commit trước WS; lọc thiết bị trước queue; index báo cáo và khôi phục DB |
| Control | Reset chỉ thành công sau ACK thực thi từ ESP; kiểm nonce/lease; lifecycle và mức cảnh báo có phiên bản; tách trạng thái gửi thông báo chưa rõ kết quả |
| FE | Giữ giao diện cũ; sửa phản hồi muộn khi đổi thiết bị, reset, báo cáo shared32, form/PIN và cleanup; chia bundle để mở nhẹ hơn |
| Thu dữ liệu | Không gán nhãn/người mặc định; thiếu HR vẫn giữ kênh khác; revision/khoảng nhãn, import/export có hash; không tự train/deploy dữ liệu mới |
| Dọn mã | Bỏ subscriber cũ và test/dependency chỉ phục vụ nó; bỏ hàm rỗng và luồng báo cáo không dùng. Giữ recipe/notebook/dữ liệu gốc cần tái hiện |

Các pipeline nghiên cứu chưa commit từ trước cũng là phụ thuộc của bản shared32 này. Khi đóng gói cần giữ chúng thành phần có thể review, không chỉ đưa header trọng số mới lên Git.

Hồ sơ nghiên cứu và header tham chiếu giữ nguyên byte qua Git, tránh CRLF/LF làm sai hash khi đổi hệ điều hành. Một số diff chỉ đổi biểu diễn xuống dòng trong Git; không đổi output notebook hoặc thuật toán. Đã đối chiếu 22 blob được bảo vệ và notebook07–14 với file đã kiểm trên máy.

## Kiểm đã chạy

- Backend **192**, AI **163**, frontend **115** kiểm thử đạt; build FE đạt.
- Build 6 profile firmware đạt. Bản sao nguồn sạch không credential/raw local cũng đạt BE/AI/FE, build 3 profile và native protocol/quality/shared runtime.
- Bản clone Git thật tại source `70eba63`:618 file, không khác nội dung source đã kiểm; notebook07–14 giữ nguyên byte, không có credential/raw/model joblib local. BE192/AI163/FE115 và build web chạy lại trên clone đạt. Manifest/log ở `backend/storage/local/release-audit/`.
- MQTT qua Mosquitto thật đạt với simulator Python và lõi firmware C++; thử restart broker/backend, ACK phiên, quyền topic và sáu trục IMU. Đây là dữ liệu SYNTHETIC trong môi trường kiểm riêng.
- ESP thật đã nhận dữ liệu DEVICE và ACK reset `APPLIED`; lượt cổ tay có HR. Chưa có mốc nhịp tham chiếu đồng thời để đánh giá sai số.
- Sau rebuild backend cuối:73 gói/75,67s, GSR/IMU đủ73; gap lớn nhất1,172s; không lỗi Serial, reset `APPLIED`. Kiểm trên bàn, HR trống là đúng.
- Soak tổng hợp 21.600 gói đạt; không thay soak ESP 2 giờ.
- Theo dõi ESP thật 2.534 gói trong **42 phút 37,5 giây**: p95 khoảng cách nhận **1,062 giây**, p99 **1,166 giây**, lớn nhất **17,407 giây**. Bài kiểm dừng sớm với **FAIL** theo tiêu chí gap tối đa 5 giây, **chưa đạt thời lượng 2 giờ**. Sau đó ESP tự phục hồi. RSSI đã quan sát khoảng −80 dBm; chưa đủ chứng cứ quy toàn bộ gián đoạn cho Wi-Fi hay mã nguồn. Không nới tiêu chí để ghi PASS.

Log/bản sao/manifest đầy đủ ở `backend/storage/local/`, dữ liệu nghiên cứu ở thư mục local đã được Git bỏ qua. Các file cá nhân, credential và raw không nằm trong gói bàn giao Git.

## Cách chạy trên máy Trung/Tân

1. Mở Docker Desktop; laptop và ESP ở LAN có thể liên lạc với nhau.
2. Cấu hình local của từng máy ở `ai/edge_firmware/include/network_config.h`; không chia sẻ mật khẩu vào Git/chat.
3. Chạy `npm run dev`, mở `http://localhost:5173`, chọn thiết bị rồi bấm **Kết nối**. Không cần DevTools hay MQTT Explorer.
4. Khi sửa cấu hình/firmware mới chạy `npm run device:flash` bằng cáp truyền dữ liệu. `npm run dev` không tự nạp.
5. Cửa sổ AI cần đủ 60 giây; sau đó kết quả mới theo bước 10 giây. Reset AI cần chờ `APPLIED` rồi mới tính cửa sổ người/lượt mới.

Máy Tân cần chạy cùng phiên bản và credential local riêng; chưa tuyên bố đã kiểm trực tiếp máy Tân.

## Giới hạn còn phải nghiệm thu

- Soak ESP 2 giờ chưa đạt; cần thử lại ở đường truyền ổn định, giữ nguyên tiêu chí và lưu cả gián đoạn. Không cần giữ cảm biến trên cổ tay suốt bài này.
- Browser runtime của phiên kiểm không khả dụng: chưa kiểm trực quan/computed layout hay đo frame→paint. Test hook/SSR/SVG không thay bằng chứng đó.
- Chưa kiểm thực tế lỗi bus/cảm biến và gửi Telegram thật. Timeout I2C 50 ms vẫn là giới hạn cần đo khi gây lỗi bus; không tự hạ thông số chưa kiểm trên board.
- Artifact final đã fit cả test lịch sử. Nghiên cứu notebook14 chưa tìm được candidate tốt đồng đều mọi cohort; giữ artifact khóa, không gán accuracy độc lập hoặc độ chính xác y khoa cho bản đang chạy.
- Raw waveform FIFO upload vẫn tách khỏi snapshot gán nhãn; `raw_recording_enabled=false` không bị sửa thành đầy đủ giả.

Đây là bàn giao phần triển khai và kết quả kiểm hiện có, **không phải chứng nhận toàn hệ thống đã đạt mọi điều kiện phát hành**. Mốc K5 chỉ đóng khi kiểm thực tế còn thiếu và CI commit cuối có bằng chứng.

## Rollback

Profile `esp32s3_legacy_model` giữ hybrid36 để quay lại có chủ đích, không tự chuyển model. Build/nạp bằng PlatformIO với đúng env này nếu cần đối chiếu. Trước rollback dữ liệu/DB giữ backup; không xóa history hay dùng DB schema cũ ghi đè DB mới. Hai header lịch sử được bảo toàn byte tại `ai/reference/firmware-before-hardening-20261203/`; không thay vào production thủ công để né version.
