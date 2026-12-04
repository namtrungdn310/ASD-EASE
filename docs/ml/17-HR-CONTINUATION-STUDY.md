# Đối chiếu HR thật và HR duy trì

Ngày bắt đầu: 03/12/2026. Mục tiêu: quyết định có đưa HR duy trì vào model hiện hành hay giữ cách xử lý thiếu. Không thay model/firmware đang chạy trong lúc thử.

## Phương án cố định trước khi chạy

- A: bộ32feature hiện tại, không bù HR thiếu.
- B: giữ HR quan sát gần nhất tối đa12giây, trọng số0,25 mỗi giây.
- C: cùng cách giữ, trọng số0,25×(1−t/12), t=1…12giây.
- D: kiểm soát thêm tổng đóng góp của chuỗi duy trì. Dùng cùng đường giảm của C, chuẩn hóa theo tổng12bước để tổng trọng số cả chuỗi không vượt0,25. Đây là phép kiểm tra bổ sung, không đổi tham số sau khi xem điểm.

Chỉ giá trị HR trung bình dùng thêm quan sát duy trì. Độ lệch, cực trị, xu hướng, sai phân và tỷ lệ/số HR quan sát vẫn tính từ quan sát thật. Không nhân giá trị BPM hoặc xác suất với0,25. Không biến đoạn vàng thành mẫu thật, không bù bằng giá trị tương lai. Hạn12s và reset theo nguồn/người/recording được áp dụng giống nhau giữa Python và C++ thử nghiệm.

Giữ ranh giới segment của bộ chuẩn bị dữ liệu gốc. WESAD loại HR có cửa sổ hỗ trợ 10 giây lấn điều kiện trước; bộ duy trì cũng reset ở ranh giới này, không bù lại dữ liệu đã loại để tránh lẫn điều kiện. Preflight v1 dừng trước khi fit do WESAD không có segment_id trên từng dòng observations; recipe v2 đối chiếu segments.jsonl và giữ nguyên quy tắc chuẩn bị gốc. Không thay giả thuyết, tham số hay tiêu chí sau khi xem điểm model.

## Dữ liệu và giới hạn

- Dùng WESAD + REAL_P01–P03 + THCS001–012 đã chốt; không thêm người hoặc đổi nhãn.
- Dùng observations.jsonl để tính lại đúng cửa sổ, giữ nguyên window_id/nhãn từ tập hiện có. A phải tái tạo được X32 hiện tại trước khi chạy model.
- Dữ liệu thiết bị lịch sử không có timestamp/mã từng nhịp độc lập. Vì vậy đây là thử nghiệm theo quan sát1Hz: mỗi bin HR hợp lệ là một quan sát, giá trị giữ bằng HR quan sát cuối, không khẳng định đã tái tạo chính xác nét vàng ngoại suy của FE. Giới hạn này phải có trong kết luận.
- Mọi dữ liệu đã từng được dùng nghiên cứu/refit. Đây là đánh giá lại theo nhóm người, không phải test độc lập mới. Không lấy điểm fit trên toàn bộ dữ liệu để báo hiệu năng.
- Giữ đúng20 nhóm liên kết đã kiểm chứng của study chọn LR/ExtraTrees; không tự tách nhỏ recording/cohort để tăng điểm. Kiểm overlap người/session/segment/thời gian ở mọi fold.

## Đánh giá

1. Ghi protocol, hash dữ liệu và hash model production trước khi chạy.
2. Tính A–D trên dữ liệu gốc và các kịch bản mất HR có thể tái hiện: đoạn4/8/12/20s; các nguồn còn lại không đổi. Mặt nạ không dựa nhãn, seed cố định và dùng chung cho A–D. Dữ liệu mô phỏng không trộn vào nguồn gốc hoặc giả là đo người mới.
3. Ba seed outer GroupCV5fold, inner3fold. Giữ LR với lưới C hiện có. Imputer, scaler, trọng số người/lớp và ngưỡng phân loại chỉ học trên inner train. Tuning chỉ ở dữ liệu outer train; dùng cùng fold cho mọi phương án.
4. Chỉ số chính: balanced accuracy cân bằng cohort/người. Báo accuracy, F1/recall stress, false positive, Brier, từng cohort và replay chính sách cảnh báo80/90/85/65 đã chốt. Replay chỉ là phân tích offline, không coi là bằng chứng thời gian đeo thật hoặc nhãn mức độ.
5. So chênh lệch theo cặp, bootstrap theo nhóm người liên kết trong cohort. Không coi cửa sổ chồng nhau là người độc lập.
6. Chạy C++ test-only, kiểm parity và thời gian/footprint. Không sửa extractor/model production để thử. Host timing không được ghi thành timing trên ESP.
7. Notebook17 lưu output từng bước, báo cáo máy đọc và báo cáo tiếng Việt. Kết thúc bằng quyết định rõ dùng/không dùng và giới hạn bằng chứng.

## Điều kiện đưa vào hệ thống

Phải đồng thời: điểm chính tăng ít nhất1điểm phần trăm; cận dưới CI95% chênh lệch >0; recall stress và specificity không giảm quá1điểm phần trăm; từng cohort không giảm quá1điểm; tỷ lệ HIGH trên nhãn0 không tăng quá1điểm; không kém hơn ở các kịch bản thiếu; parity đạt, tài nguyên có giới hạn. Không suy ra độ đúng HR từ nhãn stress. Nếu chưa đủ bằng chứng hoặc chưa tái hiện được provenance/tuổi HR thật thì không thay model đang chạy.

Trạng thái: hoàn tất. Đã chạy 15 outer fold cho bốn phương án, năm kịch bản, bootstrap 5.000 lần theo nhóm; 7 kiểm thử đạt, 312 đối chiếu Python/C++ đạt. A tái tạo đúng bộ feature hiện hành. Model, feature production và dữ liệu nguồn giữ nguyên hash. Không ứng viên nào đạt toàn bộ tiêu chí; quyết định giữ model hiện tại, không đưa HR duy trì trọng số 0,25 vào luồng AI.

Kết quả và giới hạn: [báo cáo chi tiết](17-HR-CONTINUATION-RESULTS.md). Mở [notebook 17](../../ai/notebooks/17-hr-continuation-comparison.ipynb) để xem output từng cell. Recipe cuối và checkpoint local: `ai/models/shared-stress-study-hr-continuation-v2/`. Chưa nạp prototype lên ESP; không cần nạp vì không chọn đưa phương án này vào production.
