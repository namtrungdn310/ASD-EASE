# Web laptop và PWA điện thoại

Ngày 03/12/2026. Đã setup bằng email thật, người dùng xác nhận cài CA/PWA, ghép nối và thực hiện bật thông báo. Đã mở được tên `.local` trên Safari iPhone. Giao nhận một cảnh báo AI thật khi khóa màn hình vẫn chờ nghiệm thu; không coi trạng thái đăng ký là bằng chứng giao nhận.

## Phạm vi đã chốt

- Giữ Dashboard laptop và trang điện thoại riêng; dùng chung backend và cùng mã cảnh báo.
- Điện thoại có thể cài PWA, nhận Web Push khi khóa màn hình/đóng giao diện. Không dùng Telegram hay nút gửi thử.
- HTTPS nội bộ trên từng laptop, cùng Wi-Fi. Không tự công khai dịch vụ ra Internet, không tự cài CA vào hệ điều hành.
- Một email VAPID liên hệ được dùng cho nhiều laptop. Mỗi laptop tự sinh khóa riêng/chứng chỉ local, không lấy credential từ Git.
- Không sửa thuật toán HR/model, cửa sổ 60s/10s, hiệu chuẩn, grace hoặc hysteresis/điều kiện xác nhận cảnh báo.

## Thứ tự triển khai

1. Backend: lưu đăng ký nhận push theo phiên/quyền thiết bị; hàng chờ bền gắn với cảnh báo LIVE_AI đã commit. Không chặn MQTT/thu mẫu khi gửi mạng.
2. PWA: manifest/icon, service worker chỉ cache tài nguyên ứng dụng; API, cookie, PIN, số đo và cảnh báo không cache. Mở thông báo trỏ về trang điện thoại.
3. Giao diện: QR/PIN, nút bật/tắt push theo thao tác người dùng, trạng thái HTTPS/cài PWA/quyền thông báo; giao diện laptop giữ bố cục đã chốt.
4. Setup: lệnh sinh CA/server certificate/VAPID local và gateway HTTPS. Dashboard localhost tiếp tục dùng được; link ghép điện thoại dùng origin HTTPS được cấu hình rõ.
5. Kiểm tra: phân quyền, URL push chống SSRF, lặp/retry/gone/expiry, đồng bộ ACK, SW offline/stale, flow đăng ký/QR và hồi quy ngưỡng cảnh báo.
6. Bàn giao lệnh chạy từng laptop và thao tác cài CA/PWA trên iPhone; ghi rõ bài chỉ chạy phần mềm và bài cần điện thoại thật.

## Điều kiện vận hành

Web Push cần Internet tới dịch vụ push Apple/Google/Mozilla dù ứng dụng dùng LAN. Backend/laptop phải tiếp tục chạy. iPhone cần tin CA nội bộ, thêm ứng dụng vào màn hình chính và tự cấp quyền thông báo. iOS quyết định cách trình bày/âm báo; không hứa chuông lặp khi ứng dụng đóng như vòng lặp âm thanh của trang đang mở.

## Theo dõi

- [x] Đọc luồng ghép nối, cảnh báo và UI hiện tại; xác nhận HTTPS LAN.
- [x] Backend push và kiểm tra.
- [x] PWA/service worker và kiểm tra.
- [x] QR/giao diện nhận thông báo.
- [x] Công cụ setup đa laptop, chứng chỉ và khóa local; thử bằng thư mục tạm.
- [x] Hồi quy, tài liệu kết quả và bước nghiệm thu điện thoại.
- [x] Setup bằng email thật, cài CA/PWA và ghép nối trên iPhone thật theo xác nhận người dùng.
- [ ] Nhận cảnh báo AI thật trên màn hình khóa iPhone và xác nhận hỗ trợ đồng bộ.

Xem [hướng dẫn setup](PWA-SETUP.md) và [bằng chứng kiểm tra](PWA-VERIFICATION.md). Không tự cài CA, bật firewall hoặc phát cảnh báo ra thiết bị thật trong kiểm thử.

## Địa chỉ cố định và cập nhật frontend

Đã bổ sung settings v2, tên LAN riêng từng laptop, chứng chỉ DNS SAN và Host/CORS/QR thống nhất. Máy đã setup theo IP chỉ chuyển origin chính sau bước thử tên trên iPhone; giữ CA/VAPID. Xem [kế hoạch](PWA-STABLE-ADDRESS-UPDATE-PLAN.md) và [nhật ký triển khai](PWA-IMPLEMENTATION-LOG.md).

Launcher build frontend vào thư mục riêng, chỉ đổi bản khi build thành công. Có giữ chunk cũ, queue/debounce và giới hạn lưu. PWA đọc phiên bản khi foreground, chỉ kích hoạt worker/reload sau thao tác Cập nhật; chặn cập nhật khi đang xử lý/còn cảnh báo chưa xác nhận. Không đổi logic HR/AI hoặc tự nạp ESP.
