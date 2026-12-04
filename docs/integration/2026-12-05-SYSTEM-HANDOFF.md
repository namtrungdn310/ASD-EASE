# Bàn giao hệ thống ngày 05/12/2026

## Thay đổi và phạm vi

- Giữ model `shared_lr_all15_wesad_v2`, cửa sổ 60 giây/cập nhật 10 giây, ngưỡng 80/90% và hysteresis 65/85%. Không chỉnh thuật toán HR hoặc nâng điểm chất lượng để làm đẹp kết quả.
- Firmware `0.5.6-shared32-grace`: telemetry vẫn 1 Hz; khi bắt đầu/kết thúc GRACE hoặc đổi lượt thì gửi snapshot ngay, không đợi nhịp gửi kế tiếp. Tác vụ mạng tách khỏi thu mẫu. Mobile lấy snapshot mỗi 500 ms khi đang mở, 5 giây khi ẩn; vẽ bộ đếm mỗi 250 ms. Bộ đếm trừ tuổi gói và dùng thời gian monotonic, không đặt lại 5 giây khi gói đến muộn.
- Khung cảnh báo mobile nằm trong luồng trang, có khoảng cách trên/dưới; không đè lên khung AI khi cuộn. Biểu đồ chi tiết trên mobile chỉ xem, không tooltip/điểm tương tác; desktop vẫn xem từng điểm.
- Nối đầy đủ PWA local: CA riêng từng laptop, địa chỉ `.local`, Web Push, ghép nối một lần có hạn, quản lý/thu hồi điện thoại, cập nhật phiên bản và chuông. Âm thanh vẫn tuân theo quyền trình duyệt; không thể cam kết iOS tự mở âm thanh trước thao tác người dùng.
- Cảnh báo cần xác nhận được giữ trong DB, độc lập với lượt đo đang chạy; ACK laptop/điện thoại đồng bộ. Báo cáo có lọc/xóa theo phạm vi, snapshot HR mới/duy trì và lý do có bằng chứng từ model. Không suy diễn lý do cho bản ghi cũ chưa lưu giải thích.
- Gán nhãn sau đo theo đoạn 10 giây, chọn nhóm/người; loại hiệu chuẩn đầu, giữ dữ liệu chưa gán nhãn ngoài tập train. Không sửa dữ liệu thực nghiệm trong lần bàn giao này.

## Dọn mã

- Xóa trang preview mobile tạm, log test tại root và CSS đã xác nhận không còn được tham chiếu.
- Duyệt import tĩnh/động của frontend: các module còn lại đều có đường dùng từ ứng dụng.
- Giữ nghiên cứu/notebook đối chiếu vì chúng còn được test, tài liệu và quy trình chọn model tham chiếu. Giữ profile firmware tương thích đang được CI kiểm; không coi chúng là mã thừa rồi xóa nhầm.
- Tài liệu Word và ảnh slide riêng của người dùng không nằm trong bản bàn giao. Dataset, credential, khóa CA/VAPID, header Wi-Fi, DB và log local không đưa lên Git.

## Kiểm chứng trước PR

- Frontend: 264/264 bài kiểm thử đạt; TypeScript và production build đạt.
- Backend: 317/317 bài đạt. AI: 196/196 bài đạt.
- Script dev/flash bằng transport giả và build/gateway PWA: 9/9 bài đạt; không nạp thiết bị trong bài test.
- Native C++: kiểm runtime LR/forest, chuyển GRACE, nhịp gửi, reconnect và đổi lượt đạt.
- PlatformIO: `esp32s3_network_check` và `esp32s3_serial_check` build đạt. CI tiếp tục kiểm toàn bộ profile và broker tích hợp độc lập.
- Các cảnh báo deprecation của thư viện test đã được ghi nhận; không có test bị bỏ qua để che lỗi.

## Bản clone độc lập

Đã clone chỉ từ Git, tạo .venv mới và cài đúng hai file requirements như hướng dẫn. Không sao chép node_modules, .env, header Wi-Fi, certificate hoặc dataset từ workspace gốc.

- `npm ci`, 264/264 kiểm thử frontend và production build đạt.
- 317/317 kiểm thử backend đạt trên môi trường Python mới.
- Tạo thật bộ identity MQTT/HTTP và CA/VAPID riêng trong thư mục local của clone; chạy lại giữ nguyên khóa, không thay bằng khóa workspace gốc. Wi-Fi vẫn để người cài điền, không lấy SSID/mật khẩu từ máy gốc.
- CI frontend đã được sửa để tạo .venv và cài Python dependency trước bài kiểm chứng chỉ thật. Không bỏ qua bài kiểm tra khi thiếu dependency.

Hướng dẫn máy mới: [LOCAL_SETUP.md](../LOCAL_SETUP.md), [HTTPS/PWA](PWA-SETUP.md). Kết quả CI theo từng SHA và trạng thái merge được lưu ở [PR #27](https://github.com/namtrungdn310/ASD-EASE/pull/27); chỉ merge khi các check của head hiện hành đạt.

## Giới hạn nghiệm thu

Chưa kiểm trực tiếp thay đổi mới trên iPhone/Android hoặc nạp bản 0.5.6 lên ESP trong lần này. Cần `npm run device:flash` để dùng thay đổi nhịp gửi GRACE; cập nhật web không thay firmware. Mạng chậm hoặc mở trang khi GRACE đã qua vài giây vẫn phải hiển thị thời gian còn lại thực, không luôn ép bắt đầu từ 5.

Máy mới còn cần cáp dữ liệu, Docker/WSL/ảo hóa hoạt động, LAN cho phép thiết bị liên lạc, quyền tường lửa và tin cậy CA trên điện thoại. Kiểm thử clone/CI không thay thế nghiệm thu cảm biến và quyền âm thanh trên mọi điện thoại.
