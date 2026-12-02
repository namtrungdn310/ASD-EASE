# Nhật ký nối lại và hoàn thiện các luồng

Ngày bắt đầu: **03/12/2026, giờ Việt Nam**. Theo [kế hoạch đã chốt](SYSTEM_LIFECYCLE_RECONCILIATION_PLAN.md). Trung đã yêu cầu tự triển khai liên tục từng phần, kiểm thử và bàn giao bằng chứng; không chờ xác nhận từng nhóm.

## Điểm xuất phát

- Nhánh `feature/system-hardening`, PR nháp #25 vào dev. Có bản sửa local chưa commit, gồm lifecycle v2/grace và khôi phục forecast cho tên firmware shared32; chưa coi là binary đã nạp.
- Giữ dữ liệu/notebook/model đã khóa, file cá nhân và credential local. Chỉ sửa phần được kế hoạch bao phủ.
- Rà soát trước kế hoạch đã tái hiện: HIGH hold FE luôn0; reset giữ metadataHIGH/window60; UNKNOWN bị gắn đã dịu lại; modal đổi capture còn nhãn cũ; schema nhận timeline/window mâu thuẫn.
- Kiểm mục tiêu trước kế hoạch: BE31, FE52 và native lifecycle đạt. Test xanh chưa bao phủ đủ các lỗi tích hợp vừa nêu.

## Tiến độ

| Phần | Trạng thái | Bước tiếp |
|---|---|---|
| P0: baseline/hợp đồng/tests | ĐÃ TRIỂN KHAI | Lifecycle3, fixture C++ và policy dùng chung |
| P1: firmware lifecycle/policy | ĐÃ TRIỂN KHAI | Native và build đạt; chờ nạp ESP |
| P2: cảnh báo backend | ĐÃ TRIỂN KHAI | Hai inference thật, cùng lần đo, đủ10s |
| P3: FE/countdown/điện thoại | ĐÃ TRIỂN KHAI | Test DOM/hook; visual chưa chạy được |
| P4: báo cáo | ĐÃ TRIỂN KHAI | Lưu tier/policy/measurement, adapter lịch sử |
| P5: người/nhãn/capture | ĐÃ TRIỂN KHAI | ACK đổi người, nhãn khoảng, transaction/retry |
| P6: raw thiết bị | ĐÃ TRIỂN KHAI | Recorder/serializer/HTTP; chờ transport trên ESP |
| P7: cleanup/hiệu năng | ĐÃ TRIỂN KHAI | Tách model36, bỏ impact khỏi shared, kiểm tải/restore |
| P8: nghiệm thu | PHẦN MỀM ĐẠT24/24 | CI commit mới đang chờ; hardware/visual/soak thật NOT_RUN |

## Quy tắc bằng chứng

## Kiểm tra đầu vòng tích hợp

- Đã bổ sung lifecycle v3/policy `shared-alert-v2`, định danh lần đo, timestamp HR thật và lớp nhị phân riêng với tier cảnh báo. C++ dùng xác suất canonical phần triệu để khóa biên chuyển trạng thái.
- Backend đã có bài kiểm hai inference khác sequence cách nhau 10s; gói lặp không bắn cảnh báo, UNKNOWN không tự ghi đã bình thường, grace làm đứt bộ đếm chưa báo.
- Đã sửa consumer reset/forecast/countdown và báo cáo tier; form capture và poll điện thoại đang được kiểm hồi quy. Chưa coi các phần này là nghiệm thu cuối.
- Đạt kiểm mục tiêu: 36 bài backend và native shared lifecycle. Build frontend đầu vòng tích hợp phát hiện lỗi nullable của tracker; đã sửa truy cập và chạy lại full suite.
- Baseline cục bộ: `backend/storage/local/lifecycle-baseline-20261203/`, gồm diff và manifest 618 file tracked. Không chứa credential.

## Checkpoint: đường dữ liệu và ranh giới người đeo

- Backend full đạt **205 tests**, frontend full **118 tests** ở mốc trước khi bổ sung bài kiểm mới cho raw/đổi người. Native shared lifecycle và HR recovery đạt; không thay model, detector hoặc công thức feature.
- Đã tách `ai_result.h` khỏi model36 để shared32 không cần include model cũ. Cấu hình shared mới mang phiên bản `0.5.2-shared32-rr`.
- AI_RESET 1.1 cho đổi người có `reset_kind`/ACK `measurement_id`; chờ sensing tạo snapshot mới trước ACK. Có binding người/lần đo lưu DB, đóng lượt thu cũ. Gán nhãn lịch sử không kích reset người đang đeo.
- Modal hiện có thêm gán nhãn theo khoảng; nhãn toàn lượt vẫn dùng được, mỗi capture mới xóa lựa chọn nhãn. API lưu intervals trong transaction, giữ revision và dữ liệu gốc.
- Raw portable recorder mới: queue4 batch, 50/50/20Hz, không allocation/network trên sensing; sample thiếu giữ null, queue đầy ghi loss ranges. HTTP riêng có timeout/backoff và token DEVICE, không thay MQTT live. STOP chốt phần cuối theo lưới100ms để cả ba luồng có cùng thời lượng.
- Native raw/serializer đã đạt: full/partial, cặp missing, retry payload bất biến, overflow, clock gap; **2 batch và summary qua Pydantic**. Chưa kết luận transport ESP đã đạt.
- Build firmware phát hiện API HTTPClient yêu cầu buffer mutable; đã sửa sở hữu buffer, đang build lại. Không đổi test để hợp thức hóa build lỗi.
- Kiểm USB hiện tại: **không có cổng Serial**. Vì vậy chưa nạp bản mới hoặc nghiệm thu phần cứng/đeo/soak bản mới; tiếp tục hoàn thiện các phần độc lập, không đánh dấu hardware PASS.

Không gửi Telegram thật trong kiểm tự động. Không đo cổ tay khi Trung chưa xác nhận đang đeo. Hardware/browser/CI chưa kiểm ghi NOT_RUN; test thất bại ghi FAIL. Không dùng số test hoặc build để thay số đo accuracy hay chứng minh hệ thống100% hoàn chỉnh.

## Checkpoint cuối: giới hạn và kiểm lại

- Backend cuối đạt210 bài; các kiểm tích hợp dùng fixture serializer C++ thật đã đưa lifecycle3 WARMING/READY qua broker có xác thực → DB → WebSocket, giữ đúng lớp model/tier/policy.
- Bài tải tăng tốc:21.600 frame SYNTHETIC,3 thiết bị, timeline7.200s trong196,172s thực; p95 DB→WS11,018ms, p9918,3ms, queue lớn nhất1; backup/restore toàn vẹn. Đây không phải soak2 giờ thực hoặc số đo độ trễ ESP→paint.
- Browser skill đã đọc và bootstrap nhưng báo `No browser is available`; không dùng DOM test để ghi visual PASS.
- Kiểm USB lặp lại vẫn `no ports found`. Chưa nạp0.5.2; bản cũ trên ESP không được dùng để nghiệm thu binary mới.
- Đã sao lưu SQLite trong volume hiện tại trước khi chuẩn bị cập nhật backend. Chỉ cập nhật dịch vụ ASD-EASE, không đụng container dự án khác.
- Rà CI của HEAD cũ phát hiện thiếu pandas ở job AI và numpy ở job firmware. Đã sửa cài đúng requirements nghiên cứu đã pin; không bỏ bài kiểm hoặc đổi expected để né lỗi. CI commit mới phải kiểm lại riêng.

- Vòng cuối đạt **210 backend +163 AI +126 frontend +3 launcher**, build sáu profile,24/24 nhóm kiểm tự động. [Bằng chứng đã lược dữ liệu local](verification/lifecycle-release-20261203.json) chứa phiên bản, hash model/source và các giới hạn.
- Backend/broker local đã healthy sau cập nhật; API8002 trả health OK, HTTP raw bind đúng IP LAN:8003. Giữ volume và bản backup trước cập nhật. Không có board online để kiểm nguồn DEVICE mới.

## Lỗi partial failure tìm thấy ở vòng rà cuối

- Intent đổi người từng chỉ giữ deadline monotonic trong bộ nhớ. Nếu mất ACK rồi restart hoặc không poll API, bản PENDING trong DB có thể giữ capture quá hạn.
- Đã thêm expiry epoch bền, ghi trạng thái DISPATCH_FAILED/TIMED_OUT và kiểm command ID trước cập nhật. Capture hết chờ khi intent hết hạn, vẫn giữ snapshot lịch sử; chưa ACK thì không tự gán sang người mới.
- Ba bài hồi quy mới kiểm mất ACK/restart không poll, lỗi dispatch và timeout lưu bền. Backend toàn bộ đạt213 bài sau bản sửa này; tiếp tục kiểm tích hợp/CI commit mới.
