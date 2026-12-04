# Giao diện điện thoại

Ngày cập nhật: 04/12/2026.

Mở PWA đã ghép nối trên điện thoại. Ba mục ở thanh dưới dùng chung thiết bị đang chọn:

| Mục | Nội dung |
| --- | --- |
| Theo dõi | Trạng thái kết nối, dự đoán AI, xác suất, thời lượng trạng thái; bốn cảm biến kèm biểu đồ, số mẫu và chất lượng |
| Báo cáo | Cảnh báo đã lưu, lọc tất cả/ngày/tháng, phân trang, chọn bản ghi để xem dữ liệu đo |
| Cài đặt | Giữ sáng màn hình, thông báo nền, thông tin firmware/gói dữ liệu/mô hình và ngắt ghép nối |

Nút chuông nằm trên đầu trang, luôn có thể chạm. Bật chuông chỉ chuẩn bị âm thanh, không phát tiếng thử. Chuông trong trang và thông báo hệ thống là hai chế độ riêng. Cảnh báo chưa xác nhận xuất hiện ở mọi mục; **Đã hỗ trợ** dừng chuông, **Hoãn 3 phút** dùng cơ chế hoãn hiện có. Không có cảnh báo thử hoặc thiết lập Telegram trong giao diện này.

## Quy tắc hiển thị

- Giữ màu xanh và bộ chữ của Dashboard; tiêu đề thẻ 16px, nội dung 14px, chú thích 12px, số đo 28px. Vùng bấm tối thiểu 44px. Thanh dưới có khoảng an toàn cho iPhone.
- Một khối dự đoán duy nhất; không lặp lịch sử ở trang theo dõi, không đặt bảng ngưỡng dài giữa các số đo.
- Tái sử dụng `SensorPanel`, biểu đồ, chất lượng và cách tính nhịp duy trì của Dashboard. Số mẫu là mẫu cảm biến trong cửa sổ chất lượng 8 giây, không phải số gói mạng.
- Biểu đồ giữ 60 giây, sáu khoảng 10 giây. Trên màn hình quá hẹp, tự bớt nhãn thời gian để chữ không đè nhau; giữ nguyên cửa sổ và mẫu đo. HR mới nét xanh; nhịp duy trì nét vàng đứt, tối đa 12 giây. Không ghi giá trị duy trì thành mẫu đo mới.
- Hiệu chuẩn 60 giây, ân hạn 5 giây và cập nhật AI dùng metadata firmware cùng bộ tính của Dashboard. Ngưỡng cảnh báo và điều kiện mức cao đủ 10 giây vẫn do backend xác nhận.
- Gói lặp không tăng số điểm. Đổi thiết bị/phiên/lượt đo thì tách lịch sử; dữ liệu quá hạn không hiện thành số đo trực tiếp. Quay lại ứng dụng hoặc có mạng lại thì hỏi dữ liệu ngay.

## Quyền trên điện thoại

Phiên giáo viên chỉ xem thiết bị đã ghép nối, đọc báo cáo và xác nhận/hoãn cảnh báo. Backend kiểm phạm vi cho cả danh sách lẫn dữ liệu chi tiết. Xóa báo cáo, điều khiển lượt đo, gán nhãn và nạp firmware vẫn thuộc luồng người vận hành trên laptop; không mở quyền đó qua cookie giáo viên.

## Kiểm tra đã thực hiện

- Kiểm thử hook: gói lặp, đổi lượt đo, hết hạn dữ liệu, phản hồi chậm của thiết bị cũ và gói sai thiết bị.
- Kiểm thử API: chưa ghép nối bị từ chối; thiết bị ngoài phạm vi bị từ chối ở cả danh sách và chi tiết; giáo viên không được xóa báo cáo hoặc gọi API sự kiện của người vận hành.
- Kiểm tra Chromium với dữ liệu fixture riêng ở 320, 390, 430 và 768px: không tràn ngang, thanh dưới đúng vị trí, đổi ba trang, báo cáo có dữ liệu, cảnh báo xuất hiện ngoài trang Theo dõi và dữ liệu cũ bị ẩn.
- Kiểm thử chuông 13 giây, xác nhận dừng chuông, thông báo nền và cập nhật PWA được chạy cùng nhóm thay đổi này.

Fixture không gửi vào hệ thống thật. Kiểm tra trình duyệt không thay cho nghiệm thu trực tiếp Safari/iPhone, chuông khi khóa màn hình hoặc độ chính xác cảm biến.

## Nhận bản mới

Giữ laptop chạy `npm run dev`. Trên PWA, chọn **Cập nhật** khi có bản mới; không cần cài lại CA hoặc nạp ESP để nhận thay đổi giao diện. Thiết bị đo và laptop/điện thoại tiếp tục dùng LAN đã cấu hình.
