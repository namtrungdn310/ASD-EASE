# Chuông cảnh báo giáo viên

`teacher-reveille.mp3`: đoạn từ đầu đến giây 13 từ bản người dùng chọn:

- **Nhạc chuông độc lạ: Báo thức Quân Đội** — PHÙNG THÁI TRINH.
- Nguồn: https://www.youtube.com/watch?v=O3md2FtWMrY
- Đã cân âm lượng và làm mềm đầu/cuối đoạn. Đây là đoạn trích, không phải toàn bộ bản gốc.

Dùng cho chuông trong PWA đang mở; không thay âm thông báo hệ điều hành khi khóa màn hình. Tệp được Vite đóng gói theo hash, tải và giải mã khi bật chuông. Bật chuông chỉ chuẩn bị bộ phát, không phát âm thử. Cảnh báo phát trọn 13 giây và lặp mỗi 14 giây, không cắt ngang lượt đang phát; ACK/tắt chuông dừng ngay.
