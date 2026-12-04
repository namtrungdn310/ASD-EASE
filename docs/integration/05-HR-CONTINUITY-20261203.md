# Cải thiện HR theo từng nhịp, không siết điều kiện

Ngày 03/12/2026. Giữ thuật toán RR đang dùng; không đổi sang bộ dò khác, không ép BPM về dải nghỉ. Chỉ nhận thay đổi sau đối chiếu cùng đầu vào.

## Mốc trước sửa

Snapshot code đang chạy, không chứa credential: `backend/storage/local/hr-continuity-v1-20261203/baseline/`; hash trong `baseline.json`. Bản đang nạp: 0.5.4-shared32-rr. Không ghi đè mốc này bằng Git HEAD vì working tree đã có thay đổi hợp lệ.

Rà soát đã xác nhận: timestamp HR được gia hạn theo mẫu PPG; Kalman có thể xóa cờ hợp lệ ngay sau một poll lỗi dù kết quả cũ còn mới; % thu mẫu/quang học chưa cùng điều kiện với HR sau lọc. Đã đọc log thật có thu 50 Hz và mất HR ngay trên firmware; chưa có HR tham chiếu đồng thời.

## Thứ tự và ranh giới

1. Tách nhịp được chấp nhận khỏi sample PPG; không dùng cache 50 Hz thành 50 nhịp. Sửa số đếm và tuổi HR đúng nguồn.
2. Giữ kết quả được chấp nhận trong hạn 3 giây gốc khi một poll/candidate lỗi. Không gia hạn timestamp, không giữ khi mất tiếp xúc, không dùng HR duy trì vào AI.
3. Khởi tạo Kalman bằng bằng chứng RR đã xác nhận của driver, tránh bắt chờ xác nhận trùng; cập nhật bộ lọc một lần mỗi RR mới. Không tăng ngưỡng chất lượng.
4. Đối chiếu Median 8/5/3 trên cùng dữ liệu, giữ cấu trúc RR/EMA/Kalman. Chỉ rút bớt làm mượt nếu vừa giảm trễ vừa không tăng nhận nhầm/sai số.
5. Thử bỏ mẫu quang rất yếu ra khỏi bộ dò trong debounce, giữ trạng thái lọc qua đoạn ngắn. Không tăng thời gian đếm ngược tháo tay hoặc hạ ngưỡng để nhận nhầm tiếp xúc. Không áp dụng nếu chưa có bằng chứng tốt hơn.
6. % vẫn là điểm kỹ thuật, không phải xác suất BPM đúng. Thêm lý do chờ/chưa có RR ở đúng chỗ hiện có nếu cần, không thiết kế lại UI; không tăng % cho đẹp.

Giữ model LR, 32 feature, cửa sổ 60 giây/cập nhật 10 giây, HR mới 3 giây, nét đứt tối đa 12 giây sau đó, grace 5 giây và hysteresis cảnh báo. Không đổi LED, tốc độ 50 Hz hay ngưỡng phát hiện nhịp đồng loạt.

## Cách chọn

- Dùng chung timeline để so bản trước/sau, kể cả xác định tuổi nhịp thật cho baseline có lỗi timestamp; không lấy nhiều nét xanh do gia hạn cache làm thành tích.
- Ca có nhịp: toàn dải 40–200 BPM, bước nhảy/ramp, sóng yếu, nhiễu, mất mẫu, sụt tiếp xúc ngắn. Báo độ phủ HR còn mới, tỷ lệ trong ±5 BPM, sai số khi có kết quả và thời gian bắt/hồi phục.
- Ca không nhịp: phẳng, nhiễu trắng/màu, chuyển động tuần hoàn; không cho phép tăng nhận nhầm để đổi lấy độ phủ.
- Đối chiếu raw cổ tay đã lưu, không gọi độ phủ là độ chính xác khi thiếu tham chiếu. Dùng tín hiệu công khai có HR tham chiếu đã có local nếu phù hợp; phân biệt dữ liệu ngón tay với cổ tay.
- Chốt tham số trên ca phát triển, kiểm lại seed/ca khác. Chỉ giữ ứng viên không làm giảm độ phủ HR mới trên tín hiệu sạch, không tăng sai số quá 0,5 BPM, không tăng nhận nhầm không-nhịp; phải cải thiện trễ hoặc độ phủ trên ca khó.
- Kiểm C++ thực, driver fake-I2C, FE nét đứt/tuổi mẫu và lifecycle AI. Chỉ chạy kiểm thử liên quan; không chạy CI remote.
- Đo chi phí host và build ESP, không ghi host timing thành timing board. Chưa nạp firmware trước khi đủ bằng chứng phần mềm; cần lượt đo xác nhận trên board để kết luận thực địa.

## Kết quả chốt

**Đã hoàn tất vòng đối chiếu; chưa áp dụng ứng viên nào vào firmware.** Bản tổng hợp cải thiện một số kết quả có tham chiếu, nhưng chưa chứng minh tốt hơn trên cổ tay vừa thu. Bản chỉ giữ cache còn mới làm tăng thời gian hiển thị nhầm ở một ca nhiễu. Cả hai chưa đáp ứng điều kiện “chuẩn hơn, nhanh hơn, nhạy hơn thì mới áp dụng”.

- Đã thu 40,015 giây / 2.002 mẫu từ ESP hiện tại; không nạp firmware mới để thu.
- Đã chạy 95 ca phát triển, 83 ca kiểm tra và đối chiếu riêng lượt cổ tay mới. Những con số này là ca/recording, không phải số người độc lập.
- Các kiểm tra C++ về timestamp, hạn 3 giây, mất tiếp xúc, reset và khoảng mất mẫu đạt. Đây là kiểm tra hành vi, không phải chứng nhận độ chính xác HR.
- 47 kiểm thử FE liên quan đến HR/lifecycle/telemetry đạt; kiểm tra phục hồi bộ lọc hiện tại đạt. Không chạy CI remote.
- Hash toàn bộ các file trong snapshot firmware không đổi. Không đổi model, tham số production, quality%, AI 60s/10s, nét đứt hay bộ đếm tháo tay. Không nạp firmware thử.

Xem [kết quả và giới hạn](05-HR-CONTINUITY-20261203-RESULTS.md). Lỗi gia hạn timestamp theo sample PPG **vẫn còn trong bản chạy**; không coi các phép thử đã sửa xong lỗi này trên ESP.
