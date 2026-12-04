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
- Frontend: một biểu mẫu nhập mã/nhãn sau đo, chỉ mở khi lượt vừa theo dõi kết thúc sau ân hạn mất tiếp xúc/HR. Không có nút gán nhãn thủ công trên Dashboard. Không đổi kiểu dáng Dashboard hay điều kiện nhận HR.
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

## Mốc tiếp tục ngày 03/12/2026

- Người dùng hỏi khung gán nhãn trong ảnh khi Dashboard chưa kết nối. Kiểm tra DB local xác nhận đợt 3 là lượt cũ: READY, 36 gói, 35,131 giây, không có `capture_policy`. Không coi đây là dữ liệu vừa đo hoặc bằng chứng đã loại hiệu chuẩn.
- Nút Gán nhãn ở sidebar mở thủ công lượt đã lưu, kể cả lượt cũ; đây là lối truy cập được giữ thêm khi bỏ hộp nhập người trước đo. Tên hộp “dữ liệu vừa thu” chưa phân biệt rõ lượt cũ với lượt mới.
- Luồng tự động hiện chỉ mở hộp cho lượt mới đã quan sát OPEN trong lần theo dõi hiện tại, có chính sách loại hiệu chuẩn. Chưa xác định thao tác nào đã mở hộp trong ảnh; không kết luận người dùng đã bấm nút hoặc hộp tự bật.
- Giữ quy tắc: loại 60 giây hiệu chuẩn đầu, không bỏ qua bằng nút đo lại; nhập người và nhãn sau đo. Không xóa dữ liệu cũ để che vấn đề giao diện. Không đổi model, HR/Kalman hay ngưỡng. Chưa sửa thêm giao diện trong lượt giải thích này; không chạy CI/push sau từng yêu cầu.

## Sửa sau phản hồi về nút Gán nhãn

- Nút mở lần lượt lượt cũ, nên số đợt trên hộp tăng dù chưa kết nối; không phải mỗi lần bấm tạo ra dữ liệu mới. Lối mở này không đúng quy trình người dùng yêu cầu, đã bỏ cùng callback `reviewCapture` và đường POST đóng lượt từ hook.
- `READY` đơn thuần chưa chứng minh người đeo đã tháo cảm biến: reset AI, đổi boot/phiên cũng có thể đóng lượt. Backend bổ sung `completion_reason` khi chuyển lượt theo vòng đời firmware; FE chỉ tự mở lượt đã thấy đang thu, đã loại hiệu chuẩn và kết thúc do `WEAR_LOST` hoặc `HR_EXPIRED` sau ân hạn.
- Hồi phục trong GRACE không đóng lượt/hiện hộp. Chưa kết nối, dữ liệu cũ, reset cửa sổ, reboot hoặc đổi phiên không tự hiện hộp. Lượt cũ và dữ liệu cá nhân được giữ nguyên. Thông số HR/Kalman, mô hình, thời gian hiệu chuẩn và thời gian GRACE không đổi.
- Kiểm cục bộ sau sửa: 20 tests backend liên quan capture/vòng đời và 30 tests frontend liên quan hộp nhãn/báo cáo đạt; build frontend đạt. Đã cập nhật backend local, backup DB trước khi thay container và xác nhận hash `capture_runs.py` trong container khớp nguồn. Vite đang phục vụ Dashboard không còn nút/callback gán nhãn thủ công. Chưa thử lượt tháo tay thực tế sau sửa; không chạy CI hoặc push.

## Số đợt trong lần kết nối

- Badge dùng `displayBatchNumber` riêng, bắt đầu1 trong lần kết nối hiện tại, tăng khi một lượt hoàn tất thực sự mở hộp. Poll lặp, lấy lịch sử và lưu lỗi không tự tăng số. Bỏ qua một lượt không xóa dữ liệu hoặc giảm số đợt đã hiển thị.
- Ngắt/kết nối lại, đổi thiết bị hoặc mở lại/tải lại trang đặt lại bộ đếm. ID capture và số thứ tự DB giữ nguyên; gửi nhãn vẫn theo capture_id. Không dùng `next_batch_number` của toàn bộ lịch sử làm badge.
- Đổi nhãn lịch sử thành “Lượt đã lưu gần nhất”, không gắn số đợt DB vào đó để tránh nhầm với số của lần kết nối. Các mã người đã lưu vẫn được gợi ý như trước.
- 17 tests cục bộ về hook/hộp nhãn đạt, gồm liên tiếp hai lượt, nối lại, StrictMode/tải lại và giữ nguyên dữ liệu cũ. Không thay backend/firmware hoặc chạy CI cho thay đổi số hiển thị.

## Gán nhãn bằng bảng thời gian 10 giây

- Thay phần tự nhập giây lẻ bằng bảng Giây / No stress / Stress. Ví dụ lượt36s có bốn hàng: 0–10, 10–20, 20–30, 30–36. Bảng lấy mốc đầu/cuối từ timestamp mẫu thật; chỉ hiển thị giây tròn lên, endpoint lưu vẫn là timestamp cuối+1ms để bao gồm mẫu cuối theo quy ước khoảng nửa mở.
- Bấm/kéo để tô hàng trong một cột; kéo ngược thu vùng chọn, chọn cột kia đổi nhãn, bấm ô đã chọn bỏ nhãn. Có thể bấm từng ô bằng chuột/cảm ứng hoặc Tab+Space/Enter. Pointer up/cancel và mất focus chấm dứt nét tô. Bảng cuộn khi dài và giữ hàng tiêu đề.
- Chọn ngữ cảnh quan sát ở đầu cột được dùng; không tự suy mức căng thẳng từ AI. Đoạn bỏ trống vẫn có dữ liệu gốc, không được gán nhãn hoặc đưa vào tập huấn luyện. Không cho hai nhãn chồng trên cùng hàng.
- Gộp các hàng liền nhau cùng nhãn/ngữ cảnh trước khi gọi API hiện có. Không chia vụn toàn bộ training thành đoạn10s: cửa sổ model vẫn60s, bước10s. Các đoạn nhãn ngắn hơn60s được lưu nhưng chưa tạo cửa sổ huấn luyện đầy đủ; không nối qua đoạn trống/khác nhãn để đủ mẫu.
- Giữ nguyên capture_id, chính sách loại hiệu chuẩn, ngưỡng HR, firmware và model. Không có yêu cầu nạp lại ESP hoặc thay API. Kiểm giao diện bằng trình duyệt chưa chạy được do không có browser khả dụng; không ghi visual PASS.
- Kiểm cục bộ: 9 tests frontend về chia hàng, tô/xóa/đổi cột, con trỏ cảm ứng, payload/khóa khi lưu và modal đạt; 5 tests backend capture gồm nhận nhãn theo khoảng, retry và giữ mẫu cuối/đoạn trống đạt; build frontend đạt. Không chạy CI hoặc push.

## Hiển thị ân hạn mất tín hiệu

- Log DEVICE có chuỗi ân hạn còn4879, 3875, 2871, 1868, 864ms; bộ đếm vẫn tồn tại. Cách hiển thị “Bình thường (1s)” không phân biệt với nhịp cập nhật AI, đã đổi thành dòng “Chờ tín hiệu: Ns” và badge vàng khi đang GRACE.
- Dùng deadline thiết bị để nhận ra lượt GRACE mới khi mất/có tiếp xúc nhanh giữa hai gói1Hz trong cùng measurement. Jitter thời điểm nhận không tự gia hạn mốc cũ. Không tự đếm thêm5s từ khi mở trang, không sửa thời gian ân hạn5200ms/HR15s trên firmware.
- 31 tests cục bộ countdown/lifecycle/báo cáo đạt. Build đạt trước lần gom hiển thị cuối; kiểm build lại cùng phần giao diện gán nhãn tiếp theo. Chưa xác nhận trực quan bằng browser.

## Yêu cầu đang triển khai tiếp

- Bảng gán nhãn thời gian là mặc định, bỏ checkbox và hai câu hướng dẫn người dùng chỉ định. Thêm chọn No stress hết/Stress hết.
- Người đeo: chọn nhóm Cá nhân hoặc trường có sẵn, mã cũ hoặc mã kế tiếp, thêm trường mới. Đối chiếu15mã đã thu (REAL_P01–03 và THCS_HO_NGHINH_001–012), không tạo dữ liệu đo giả; lưu registry và kiểm trùng khi hai người cùng tạo mã.

## Bảng mặc định và danh sách người đeo

- Bỏ checkbox/tách chế độ, các ô nhập nhãn cả lượt và hai câu hướng dẫn được yêu cầu bỏ. Bảng10s luôn hiển thị; No stress hết/Stress hết tô toàn bộ rồi vẫn chỉnh từng đoạn được. Ngữ cảnh vẫn xác nhận riêng, không tự lấy kết quả model làm nhãn.
- Bộ chọn gồm Trường/Nhóm và Người đeo. Không tự chọn người đầu danh sách. Cá nhân hiện có1–3, gợi ý4; THCS Hồ Nghinh hiện có001–012, gợi ý013. Seed chỉ chứa các mã thật từ intake manifest, không tạo CaptureRun hoặc mẫu đo giả.
- Thêm trường bằng tên; backend chuẩn hóa prefix ASCII, lưu nhóm bền. Các mã đã lưu/nhập dữ liệu cũng được bổ sung vào danh sách, không ép đổi mã cũ. Người đã có mã được chọn lại khi đo thêm.
- GET `/api/v1/dataset/subjects` và POST `/api/v1/dataset/subject-groups` yêu cầu operator auth như capture. POST label thêm hai trường tùy chọn `subject_group_id`, `create_subject`; API cũ vẫn dùng được. Đăng ký mã mới cùng transaction lưu nhãn: lỗi không tiêu tốn mã, retry cùng capture không tạo người mới, mã đã được lượt khác dùng trả409 để tải lại danh sách.
- Chống trùng trong cùng backend; không tuyên bố tự đồng bộ registry giữa hai backend độc lập trên hai máy. Không đổi raw/model/firmware/điều kiện HR. Mốc ngữ cảnh lần trước trong tài liệu là lịch sử; cách chọn mã hiện hành là dropdown, không phải nhập tự do.
- Kiểm cục bộ cuối: 57 tests frontend liên quan lịch, danh sách người, đếm ngược, báo cáo và capture đạt; 19 tests backend về registry/capture/hiệu chuẩn đạt; build đạt. Đã backup và cập nhật backend local. GET danh sách qua HTTP có xác thực trả200: Cá nhân3mã, kế tiếp REAL_P04; THCS Hồ Nghinh12mã, kế tiếp013. Không chạy CI/push/nạp ESP; chưa có kiểm trực quan bằng browser khả dụng.

## Khoảng thời gian hiển thị bằng thời lượng

- Theo yêu cầu, thay hai mốc bắt đầu–kết thúc bằng một giá trị giây/phút (45giây, 1phút, 1phút10giây) ở card AI và cột Khoảng thời gian của báo cáo. Dùng chung bộ định dạng; cột Thời điểm vẫn giữ ngày/giờ, trục biểu đồ không đổi.
- Giữ cách tính sẵn có: card lifecycle3 là độ dài cửa sổ dữ liệu dự đoán (`window_end_boot_ms - window_start_boot_ms`, thường60s); báo cáo là `duration_ms` của đợt cảnh báo. Không biến thời lượng cửa sổ thành thời gian trạng thái được duy trì. Chưa có khoảng đo hợp lệ thì hiện dấu gạch; một bản ghi cảnh báo đơn lẻ chưa suy ra thời lượng đợt.
- 27 tests cục bộ liên quan dự đoán/báo cáo và build frontend đạt; không đổi firmware/backend/model, không chạy CI.

## Kết nối mới bắt đầu lại và đồng bộ HR/GRACE — 2026-12-03

Yêu cầu mới: bấm Ngắt rồi Kết nối khi đang hiệu chuẩn cũng phải đo lại từ đầu; HR hiện gạch phải khớp lý do/mốc chờ5s, không chờ thêm sai lệch giữa hai khung. Không siết điều kiện HR hoặc bỏ quy tắc duy trì15s.

Kết quả đọc code: `disconnectDevice` hiện chỉ đóng WS, giữ ESP chạy và giữ map lịch sử; vì vậy nối lại tiếp tục measurement. Firmware đã nhận AI_RESET1.1 với SAME_SUBJECT và ACK measurement_id, nên có thể dùng giao thức hiện tại, không cần đổi driver/model/nạp firmware chỉ để thêm reset kết nối.

Đã triển khai:

1. API reset thêm `restart_capture` và mã yêu cầu kết nối (`monitoring_id`), vẫn gửi AI_RESET1.1/SAME_SUBJECT trên MQTT. Không dùng NEW_SUBJECT/không tự gán mã người. Busy khác mã yêu cầu phải trả lỗi, không âm thầm dùng lại reset của lần kết nối trước.
2. `prepare_reset` cho kết nối mới đóng capture cũ (giữ dữ liệu), đặt gate ban đầufalse, episode mới và `awaiting_measurement_id` cũ. `advance_gate` không mở gate từ packet READY cũ; chỉ bỏ barrier khi measurement đổi. ACK thật áp dụng reset; pending không ghi capture. Lỗi ACK vẫn không được lấy cửa sổ cũ làm đã hiệu chuẩn.
3. FE xóa lịch sử/HR/dự đoán cũ khi ngắt/kết nối. Với lifecycle3, đợi frame đầu để gọi reset, đợi APPLIED và packet measurement_id mới rồi mới báo live/hiện kết quả. Retry socket do mạng không reset lặp. Hủy/đổi thiết bị bỏ phản hồi cũ, lỗi hiển thị và cho thử lại. Firmware legacy giữ đường đọc tương thích; cơ chế ACK-bound dùng firmware lifecycle3 hiện tại.
4. HR: sau tiếp xúc chập chờn, cho phép hiển thị nhịp duy trì trở lại khi firmware xác nhận READY/WARMING trong cùng measurement. Tuổi nhịp vẫn tính từ mẫu thật, tối đa15s; mất tiếp xúc hiện tại vẫn ngừng hiển thị ngay. Không mang HR sang measurement mới, không gia hạn nhịp từ gói lặp, không đưa giá trị trình bày vào raw/train.
5. Firmware0.5.4: nếu đã bắt được HR trong lúc hiệu chuẩn, nhịp hết hạn15s cũng bắt đầu GRACE5,2s giống READY. Trước nhịp đầu tiên chỉ chờ nhận nhịp, không tự chạy vòng GRACE. Hồi phục trước hạn giữ lượt; hết hạn xóa cửa sổ, yêu cầu HR mới. Giữ nguyên driver, LED, Kalman, mô hình và ngưỡng chất lượng. Phần reset kết nối dùng giao thức1.1 đã có; thay đổi GRACE lúc hiệu chuẩn cần nạp firmware0.5.4.

Kiểm cục bộ: 77 tests frontend về hook thật, kết nối lại/abort/lỗi reset, tự nối WS, HR hồi phục/expiry, lifecycle và cảnh báo đạt; 24 tests backend reset ACK/gate/busy/lỗi và capture đạt; build frontend đạt. Native C++ đạt với model LR đang dùng và profile rollback, gồm mất HR trong lúc hiệu chuẩn, hồi phục và hết hạn. Đã backup SQLite và cập nhật riêng backend local, giữ volume/broker và các dự án khác. Chưa coi đây là bằng chứng đo cổ tay hoặc kiểm trực quan trên browser. Không chạy CI/push; không ghi đè file cá nhân/raw/model.

Card AI chỉ nhận cảnh báo đúng measurement/model/feature/policy hiện tại; cảnh báo cũ chưa xác nhận vẫn được giữ ở lịch sử/điện thoại, không đưa thành kết quả của lượt mới. Thang biểu đồ cũng tách theo measurement để không giữ thang của lượt trước khi đổi lượt.

Đã build profile shared_check, sau đó nạp firmware0.5.4 qua COM7 bằng `npm run device:flash`. Kiểm trực tiếp ESP → MQTT → backend → WebSocket với cookie người vận hành: nhận gói DEVICE0.5.4, reset1.1 trả APPLIED, measurement_id1→2, gói mới WAITING/cửa sổ0s/xác suất null. Không yêu cầu đặt tay cho bài này; chưa xác nhận thời gian rút tay trên giao diện hay thay đổi độ chính xác HR. Bổ sung ca GRACE lúc WARMING để đảm bảo5s thay đồng hồ hiệu chuẩn đang tạm ngừng.

## Thu gọn khung gán nhãn

- Đặt trường/người đeo trước bảng; thời lượng và số gói nằm trên một dòng. Lịch sử cũ vẫn có trong mục “Lượt đã lưu”, mặc định thu gọn.
- Mỗi cột No stress/Stress có nút “Chọn hết” ngay tại tiêu đề. Ô chọn chỉ hiện dấu tích, giữ kéo tô, bấm/keyboard để đổi hoặc bỏ chọn; không lặp tên nhãn trên từng hàng.
- Bảng giữ các đoạn10s và phần cuối đúng thời gian thực. Thanh cuộn ẩn, tiêu đề cột cố định; phần thân hộp có thể cuộn nhưng hàng nút lưu không bị cuộn mất. Dùng font, màu xanh logo và màu trạng thái theo Dashboard; thao tác cảm ứng có vùng bấm tối thiểu44px.
- Không đổi API, điều kiện hiệu chuẩn, mã người, dữ liệu gốc hoặc cách gộp nhãn. 27 kiểm thử cục bộ về lịch, lưu dữ liệu và lifecycle đạt; build frontend đạt. Chưa có browser khả dụng để xác nhận bố cục trực quan; không ghi visual PASS. Không chạy CI/push.

## Nhịp duy trì12s và đối chiếu trọng số HR — 2026-12-03

- Theo yêu cầu mới, số giây trên dòng “Đang duy trì” tính sau hạn HR mới3s và hiển thị1–12s. Tuổi nhịp thật vẫn được giữ riêng: tổng hạn3+12=15s từ `hr_measured_at_boot_ms`, không gia hạn từ gói lặp. Tooltip cho biết tuổi nhịp thật; chú thích nét đứt đổi thành tối đa12s. Không thay giá trị BPM, bộ lọc, firmware, GRACE hoặc dữ liệu huấn luyện. 47 tests FE liên quan và build đạt; không cần nạp ESP cho thay đổi hiển thị này.
- Đã tìm thấy logic trọng số1/0,25 ở `processing/edge_ai_inference.h::extractHrFeatures` và Python `edge_features.py`. Đây là bộ36feature cũ; không phải bộ đang chạy khi `ASD_USE_SHARED_MODEL=1`.
- Luồng hiện hành: `main.cpp` → `SharedEdgeAiInference` → `SharedFeatures` → `shared_lr_all15_wesad_v2`. HR hợp lệ (tuổi≤3s, tiếp xúc và phạm vi hợp lệ) vào thống kê cùng trọng số; HR thiếu giữ NaN. Có `hr_observed_bins`/`hr_observed_ratio`. Bộ tiền xử lý model xử lý feature thiếu theo tham số đã học từ tập train. Không có nhánh HR duy trì trọng số0,25 trong luồng này.
- Nét vàng do `heartRateDisplay.ts` tạo trên FE, không gửi ngược vào ESP hoặc ghi đè `hr_bpm`/raw. Vì vậy AI hiện không coi nét vàng là mẫu thật, nhưng cũng chưa dùng nó với trọng số0,25. `model__sample_weight` khi train là cơ chế khác, không chứng minh đã có trọng số HR xanh/vàng.
- Nếu triển khai1/0,25: cần định nghĩa cách duy trì HR nhân quả trên ESP và Python, tuổi mẫu và cờ nguồn riêng; đồng bộ thống kê có trọng số, kiểm parity, phiên bản feature và huấn luyện/đánh giá/export lại trên dữ liệu đã chốt. Không lấy giá trị vàng của browser làm đầu vào thiết bị; không nhân BPM hoặc xác suất với0,25. Hệ số0,25 là giả thuyết cần đánh giá, không phải độ chính xác25% đã đo. Chưa thay model ở bước kiểm tra này.
