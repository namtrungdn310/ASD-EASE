# Nhóm 1 — Báo cáo AI dùng dữ liệu đã lưu

Ngày: **02/12/2026**. Nhánh: `fix/ai-report-data-integrity`.

## Phạm vi

Triển khai nhóm 1 và phần lịch sử tối thiểu 7A cần cho báo cáo. Giữ bố cục bảng/chi tiết và đường live hiện tại. Không đổi thuật toán HR, Kalman, model, ngưỡng, nhịp lấy mẫu, firmware hoặc bộ dữ liệu ML. Các sửa đổi local cảnh báo giáo viên có từ trước vẫn được giữ.

## Thay đổi

- SQLite schema v2 bổ sung `telemetry_history` và liên kết sự kiện với snapshot. Mỗi gói được chấp nhận lưu cả số đo nullable, chất lượng, dự đoán, thiết bị, phiên, boot/kết nối, nguồn, phiên bản và giờ nhận UTC.
- Snapshot/cursor/sự kiện được ghi trong cùng transaction. Gói trùng không tạo thêm lịch sử hoặc broadcast; lỗi lưu không công bố nhận thành công. Có lưu NORMAL/CALIBRATING để ngắt nhóm cảnh báo đúng chỗ.
- Migration từ v0/v1 sao lưu DB trước, chạy trong transaction và không gán số đo/boot/model cho bản ghi cũ. Chạy lại v2 không sửa tiếp. Không chạy migration lên DB đang dùng trong phiên làm việc này; backend sẽ nâng khi khởi động bằng code mới.
- `/api/v1/reports/ai` giữ phân trang 10 dòng mặc định. Nhóm quan sát chỉ nối khi cùng thiết bị/phiên/boot/nguồn/firmware/model/schema, có lịch sử xác định và hai mốc nhận + thiết bị cách nhau tối đa 5 giây. NORMAL, không có dự đoán, đổi scope hoặc gap lớn sẽ tách nhóm. Bản cũ thiếu boot đứng riêng.
- API chi tiết `/api/v1/reports/ai/{event_id}/history?device_id=...` đọc snapshot tối đa 60 giây theo đồng hồ thiết bị trước sự kiện đã chọn, cùng scope, không lấy gói nhận sau sự kiện. Giới hạn 1.000 gói, có cờ `truncated`, không nội suy/bổ sung số đo. Cả đọc/xóa đều giữ xác thực operator hiện có; truy event của thiết bị khác trả 404.
- Frontend bỏ đường sin/cos, không ghép live buffer bằng cách đoán epoch/giây/UTC, không tạo lý do từ xác suất. Lý do chưa có nguồn thì hiển thị `—`.
- Biểu đồ chỉ dùng giá trị thiết bị đã gửi. HR null giữ null, khoảng gói lớn hơn 2,5 giây có ngắt đường. Không dựng thêm HR dự báo vào báo cáo. Nhịp tạm tính ở Dashboard live giữ nguyên.
- Khi đổi bản ghi/trang/thiết bị, hủy yêu cầu cũ, có trạng thái tải/lỗi/thử lại; tải trang và khởi động lại backend không phụ thuộc bộ đệm trình duyệt.

## Ý nghĩa các trường

| Trường | Ý nghĩa |
|---|---|
| `created_at`, `ended_at`, `received_at` | Giờ UTC backend nhận gói; bảng ghi **Thời điểm nhận** |
| `timestamp_ms`, `end_timestamp_ms` | Mốc monotonic đầu/cuối trên thiết bị trong cùng scope |
| `duration_ms` | Chênh hai mốc thiết bị, không lấy số gói thay số giây; một gói chưa chứng minh thời lượng |
| `record_count` | Số gói đã ghi nhận trong nhóm, không phải số lần suy luận độc lập |
| `inference_count`, `inference_id` | Chưa xác định: `null`, vì firmware chưa gửi mã lần suy luận |
| `window_kind` | `observation_context`: khoảng quan sát, chưa khẳng định là cửa sổ model đã dùng |
| `model_window_known` | `false` cho giao thức hiện tại |
| `reason` | `null` khi chưa có giải thích được ghi nhận từ nguồn suy luận |
| `status=unavailable` | Sự kiện cũ không có snapshot/boot xác định; không sinh biểu đồ thay thế |

Không lấy timestamp monotonic ESP cộng/trừ với UTC laptop để tạo giờ đo. Xác suất của nhóm là giá trị cao nhất **quan sát được** trong nhóm; không phải xác suất trung bình của một cửa sổ suy luận mới. Nguồn SYNTHETIC được ghi rõ là mô phỏng trong bảng và chi tiết.

## Kiểm chứng và phần còn lại

Đã kiểm ngày 02/12/2026:

| Kiểm tra | Kết quả |
|---|---|
| Toàn bộ test backend | **178 đạt** |
| Toàn bộ test frontend | **112 đạt** |
| Build frontend TypeScript/Vite | **Đạt**; còn cảnh báo kích thước bundle trên 500 kB có từ trước |
| Migration v0/v1, sao lưu, khôi phục, chạy lặp | Đạt trong DB kiểm thử riêng |
| Đọc lại lịch sử sau khi mở lại kết nối DB | Đạt; dữ liệu không phụ thuộc live buffer |
| Scope boot/phiên/nguồn/model/thiết bị, giới hạn 60 giây/1.000 gói | Đạt |
| Gói trùng, rollback snapshot/cursor khi lưu sự kiện lỗi | Đạt |
| Bản cũ không có số đo/boot; HR null; gap | Đạt, không dựng số đo thay thế |
| DOM: đổi nhanh cảnh báo, hủy request, phản hồi cũ tới muộn, remount như F5 | Đạt bằng React/jsdom và Recharts thật với kích thước fixture |
| Kiểm lại bộ dữ liệu đối chiếu từ bước trước | Đạt; fingerprint `ccb1169d6165…` giữ nguyên |
| Trình duyệt thật / ESP / CI remote | **CHƯA CHẠY** trong lượt này |

Lệnh đã chạy:

```powershell
# Từ backend
..\.venv\Scripts\python.exe -m pytest -q

# Từ root
node --test --test-reporter=dot frontend/tests/*.test.mjs
npm --prefix frontend run build
.\.venv\Scripts\python.exe scripts/rebuild_device_dataset.py --verify ai/data/collected/imports/8f186d8c7ada/rebuilt-ccb1169d6165
git diff --check
```

Để dùng code mới: dừng lệnh dev hiện tại bằng Ctrl+C rồi chạy lại `npm run dev` ở root. Script hiện có nhận thay đổi backend và build lại image khi cần; backend nâng SQLite có backup trước. Không cần nạp lại firmware cho phần báo cáo này. Sự kiện cũ không có snapshot vẫn không thể khôi phục số đo chỉ bằng migration.

Kiểm thực tế tiếp theo: kết nối ESP như bình thường, có gói ATTENTION thì mở Báo cáo AI, chọn bản ghi; tải lại trang và khởi động lại backend để đối chiếu số đo/boot/phiên. Không tạo cảnh báo giả hoặc gửi Telegram để có dữ liệu thử. Chưa có ATTENTION thì trang trống là kết quả đúng.

Chưa xác minh giao diện bằng trình duyệt thật hoặc dữ liệu ESP trong lượt triển khai này. Trình duyệt tích hợp hiện không khả dụng; không tuyên bố hardware/visual PASS từ unit test.

Phần sau thuộc nhóm 7B: retention, dọn dữ liệu theo chính sách và tối ưu truy vấn khi lịch sử lớn. API hiện không đọc payload toàn lịch sử để lập bảng, đọc payload chi tiết được giới hạn; việc đếm/gộp bảng vẫn duyệt metadata sự kiện của thiết bị. Dung lượng DB tăng theo thời gian vận hành, chưa tự xóa lịch sử người dùng.

Giao thức hiện tại thiếu mã lần suy luận, mốc cửa sổ model và provenance HR từng nhịp, nên chưa thể khẳng định chuỗi quan sát chính là đầu vào model hay số HR nào là nhịp mới/duy trì bên trong firmware. Muốn xác nhận những phần này cần bổ sung metadata có phiên bản ở nhóm đồng nhất đặc trưng; không đoán bằng xác suất hoặc nhịp gói.
