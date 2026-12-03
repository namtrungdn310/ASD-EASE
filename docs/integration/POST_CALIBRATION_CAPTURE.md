# Khôi phục thu dữ liệu sau hiệu chuẩn đầu

Ngày 03/12/2026. Nhánh `fix/post-calibration-dataset-capture`.

## Quy tắc đã có từ trước

Code ở mốc `843f743:frontend/src/hooks/useDatasetCapture.ts` ghi rõ: bỏ hiệu chuẩn60s, thu sau đó, tháo tay hết ân hạn5,2s thì mở gán nhãn. Khi chuyển lưu bền sang backend, `observe_capture` đã nhận mọi snapshot, làm mất điều kiện này. Đây là phần bỏ sót, không phải yêu cầu mới.

1. History/raw và Dashboard vẫn nhận dữ liệu để kiểm tra. Lượt gán nhãn mới chỉ bắt đầu khi ESP xác nhận hoàn tất cửa sổ60s đầu, không lấy thời gian mở trang hoặc số gói làm đồng hồ.
2. Reset khi chưa hoàn tất hiệu chuẩn không mở cổng thu. Reset cùng người sau khi đã hoàn tất giữ mốc đã hoàn tất; không biến mỗi cửa sổ AI10s thành một lượt/người mới.
3. GRACE không đưa gói mất tiếp xúc vào lượt gán nhãn. Hồi phục trước5,2s tiếp tục; hết ân hạn đóng lượt. Thời gian thiếu không bị nén hoặc điền mẫu.
4. Boot mới, đổi model/firmware hoặc measurement mới do mất đeo/đổi người phải xác nhận hiệu chuẩn lại. Mất/nối mạng, F5 và đổi mức stress không tự mở cổng sớm.
5. Chỉ nhập mã người và nhãn khi kết thúc đo. Bỏ hộp nhập người trước đo; vẫn giữ ranh giới lượt và phiên bản. Lượt cũ chờ nhãn không tự bật khi Kết nối/F5, có thể mở lại chủ động.
6. Không xóa/sửa nhãn, raw, artifact hoặc lượt lịch sử đã có. Lượt mới mang policy riêng để phân biệt dữ liệu đã loại hiệu chuẩn và dữ liệu lịch sử.

## Các phần triển khai và kiểm chứng

- Backend: cổng thu lưu bền theo boot/lần đeo, policy lưu mẫu rõ ràng, pause GRACE, kết thúc khi hết ân hạn; truy vấn/export dùng cùng bộ lọc mẫu.
- Frontend: một biểu mẫu nhập mã/nhãn sau đo, mở khi lượt vừa theo dõi hoàn tất; nút gán nhãn mở lại dữ liệu lưu. Không đổi kiểu dáng Dashboard hay điều kiện nhận HR.
- Tests: ban đầu chưa đeo, warmup, reset ở40s còn20s, không HR nhưng hoàn tất warmup, reset sau warmup, grace/recovery/expiry, restart backend, boot/model/người mới, export/import và phản hồi cũ của UI.
- Không retrain hay đổi LR/Kalman/driver trong thay đổi này. Kiểm thử phần mềm không được ghi thành nghiệm thu đo người thật.

## Tiến độ

- Đã khôi phục gate lưu bền, pause/finish và cùng một phép lọc khi đọc/xuất. Lượt mới có `capture_policy`, `wear_episode_id` và mốc backend xác nhận đủ60s; không tuyên bố mốc đó là thời điểm hoàn tất chính xác nếu backend tham gia giữa lượt.
- Đã bỏ `WearerDialog` và đường preview cũ; nhập mã/nhãn cuối lượt, không tự chọn người trước. Nút Gán nhãn mở lại dữ liệu đã lưu. Lượt cũ giữ nguyên và có thông báo chưa xác nhận đã loại hiệu chuẩn.
- Kiểm cục bộ: **222 backend tests, 136 frontend tests**, build frontend đạt; C++ serializer→MQTT thật cô lập→DB→WebSocket đạt; manifest LR1038probe không sai lớp. Không đổi artifact LR, RR/Kalman hoặc driver; không huấn luyện lại.
- Đã backup SQLite và cập nhật riêng backend local của ASD; health đạt, SHA nguồn gate trong container khớp file trên máy. Giữ volume và broker. Không chạy CI/push theo yêu cầu.

## Đối chiếu logic với bài kiểm tra

| Quy tắc | Bằng chứng |
|---|---|
| Còn20s thì reset không được thu trước khi đủ | `test_reset_with_twenty_seconds_left_cannot_open_capture_early` |
| Reset sau khi đủ60s, restart backend vẫn giữ mốc | `test_completed_initial_gate_survives_operator_reset_and_backend_restart` |
| GRACE dừng lấy mẫu, đặt lại tiếp tục, hết hạn đóng lượt | `test_grace_pauses_samples_recovery_keeps_run_and_expiry_finishes_it` |
| Không thêm cổng HR nghiêm ngặt | `test_missing_hr_is_not_an_extra_gate_after_sixty_seconds` |
| Boot/model/người khác không thừa hưởng gate cũ | hai test `test_new_boot_or_model...` / `test_new_subject_gate...` |
| Legacy rơi CALIBRATING sau tháo tay vẫn kết thúc đúng | `test_legacy_calibrating_after_no_contact_still_finishes_after_grace` |
| Chỉ xuất mẫu sau hiệu chuẩn, gán mã nhập sau và kiểm hash | `test_new_subject_gate_label_and_export_are_post_calibration_and_keep_identity` |
| F5 không bật lượt cũ, form không bị poll đóng, đổi thiết bị bỏ phản hồi cũ | `frontend/tests/use-dataset-capture.test.mjs` |

Đây là phạm vi đã kiểm được cho luồng capture/nhãn. Chưa có lượt đo người thật sau bản sửa này; không suy các test trên thành chứng minh đã rà hết mọi logic toàn hệ thống hoặc độ chính xác sinh học.
