# Kế hoạch hoàn thiện toàn hệ thống ASD-EASE

Ngày chốt: **02/12/2026** — Trung và Codex.

**Bổ sung mới đã xác nhận:** đợt thực nghiệm có 12 người THCS (001–012), không có P01; ba mã REAL thuộc bộ cũ. Đã lưu metadata, sửa đúng lượt 48 của người 011 từ không stress sang stress nhẹ và tái tạo bundle riêng. Đợt THCS có 727 snapshot, chỉ người 011 có nhãn stress (59 snapshot); không đủ để tự huấn luyện/kiểm chứng stress ở người mới khi tách theo người. Xem [ghi chú thực nghiệm](ml/10-FIELD-ANNOTATIONS.md). Giữ bundle nguồn cũ và model làm đối chứng.

**Trạng thái: ĐÃ CHỤP DỮ LIỆU/NGUỒN/MODEL VÀ TRIỂN KHAI BE/FE NHÓM 1 + LỊCH SỬ TỐI THIỂU 7A; CHƯA NGHIỆM THU ESP.**

Ngày 02/12/2026, Trung đã bổ sung file ở root. Kết quả: 15 mã người, 49 đợt, 8.971 mẫu; hai mã có cả hai nhãn, 13 mã chỉ có nhãn không stress. Đã giữ snapshot và manifest local, chưa ghi đè dữ liệu canonical hoặc thay model. Xem [báo cáo tiếp nhận](ml/08-DEVICE-DATA-INTAKE.md).

Theo yêu cầu triển khai bước tiếp theo, đã tái tạo raw/nhật ký/CSV ở thư mục riêng: 715 cửa sổ, giữ đủ các đoạn ngắn/thiếu/gap. Bản đối chứng nguồn/model đã có hash; baseline phần cứng chưa đo. Xem [kết quả và lệnh kiểm](ml/09-DEVICE-DATA-REBUILD.md).

Tài liệu này lưu quyết định, phát hiện và kế hoạch để tiếp tục được sau khi đổi hội thoại hoặc compact context. Nhóm 1 và phần lịch sử tối thiểu 7A đã triển khai theo yêu cầu mới: [kết quả, kiểm thử và giới hạn](AI_REPORT_DATA_INTEGRITY.md). Các nhóm khác tiếp tục theo bảng tiến độ, chưa coi toàn hệ thống đã hoàn tất.

## 1. Yêu cầu đã chốt với Trung

- Tân đã thu dữ liệu trên **nhiều người**, mỗi người có **mã riêng**. Không được kết luận chỉ có một người từ tên artifact `REAL_P01`.
- Trung đã thực nghiệm và đánh giá cảm biến đủ nhạy, xác suất AI hiện tại tương đối ổn. Giữ bản đang hoạt động tốt làm mốc đối chứng.
- Ưu tiên AI phản hồi nhanh hơn, phục hồi nhanh hơn và giữ độ nhạy. Không tự tăng ngưỡng chất lượng, kéo dài thời gian xác nhận hay thêm điều kiện chặn HR/AI để làm kết quả trông đẹp hơn.
- Giữ hướng thuật toán HR/Kalman và model hiện tại trước khi có bằng chứng so sánh. Mỗi lần chỉ thay một nhóm yếu tố có thể đo tác động.
- Đánh giá đồng thời độ đúng, tỷ lệ có kết quả, độ trễ, độ nhạy và báo nhầm. Ít báo nhầm bằng cách thường xuyên không đưa ra kết quả chưa được coi là cải thiện.
- Giữ luồng ESP → Wi-Fi LAN → MQTT → backend → WebSocket → frontend. Việc lưu raw hoặc gửi thông báo không được chặn đường live.
- Giữ bố cục, logo và hướng giao diện Trung đã duyệt; chỉnh những điểm cần cho nghiệp vụ, tính nhất quán và trải nghiệm.
- Yêu cầu ban đầu là ghi kế hoạch rồi dừng chờ file. Sau đó Trung yêu cầu tái tạo và triển khai nhóm 1; bộ đối chiếu và code nhóm 1/7A đã xong. Không huấn luyện lại, đổi model, nạp ESP hoặc gửi thông báo thật trong các bước này.

## 2. Trạng thái Git và phần đang làm dở

- `dev` đã nhận cập nhật của Tân qua PR #24: commit `843f743`.
- PR #23 được đóng sau khi toàn bộ thay đổi đã tích hợp qua PR #24. Cách này giữ quy tắc review và ngoại lệ dành cho PR chủ repo; không thay bảo vệ nhánh.
- CI trên commit `dev` sau merge đạt 6/6: <https://github.com/namtrungdn310/ASD-EASE/actions/runs/46790249370>.
- Thư mục làm việc: `D:/Projects/asd-ease`.
- Nhánh khi bắt đầu rà soát: `feature/teacher-alerts-integration`, xuất phát từ `843f743`, đã khôi phục các sửa đổi cảnh báo giáo viên chưa commit. Đã chuyển sang `chore/device-dataset-rebuild` cho bước tái tạo; các sửa đổi cũ vẫn được giữ nguyên trong working tree, không đưa chung vào commit dữ liệu.
- Nhánh hiện tại cho nhóm 1: `fix/ai-report-data-integrity`. Các phần cũ chưa commit vẫn còn; chưa tự commit/push/merge chung các phạm vi.
- Đã xử lý ba file conflict khi khôi phục: `edge_ai_inference.h`, `edge_ai_upgrade_test.cpp`, `Dashboard.tsx`. Giữ cả hybrid/Kalman mới và phần cảnh báo đang làm dở.
- Bản dự phòng local có nhãn `backup/local-teacher-alerts-before-dev-sync-2026-12-02`. Không dựa vào số thứ tự stash vì nó có thể đổi. Không xóa stash hoặc ghi đè thay đổi chưa commit.
- Có worktree dùng để rà soát PR tại `D:/Projects/asd-ease-pr23`. Không nhầm với thư mục làm việc chính.
- Phần chưa commit trải qua firmware, backend, frontend, bridge ghép điện thoại và kiểm thử. Khi triển khai, tách đúng phạm vi từng nhánh; không đưa toàn bộ vào một commit AI.
- Các số nhánh 1–9 trong tài liệu này là **chín nhóm hoàn thiện sau rà soát**, không phải số phase hoặc số nhánh của kế hoạch tích hợp cũ.

Nguồn tham chiếu Git: [PR #24](https://github.com/namtrungdn310/ASD-EASE/pull/24).

## 3. Dữ liệu và cách tiếp nhận

### 3.1. Kiểm kê tại thời điểm lập kế hoạch

| Thành phần | Hiện trạng trên máy Trung |
|---|---|
| `ai/data/collected/raw_captures.jsonl` | Chưa có |
| `ai/data/collected/captures_log.jsonl` | Có một đợt, chưa có `subject_id` trong bản ghi đó |
| `ai/data/collected/device_dataset.csv` | Có, chưa chứng minh khớp bộ thực nghiệm mới của Tân |
| `ai/models/device/real-p01-v1/report.json` | Ghi 25 đợt, 9 phiên, 6.659 mẫu, danh sách mã gồm `REAL_P01` |

Báo cáo trên chưa đại diện được toàn bộ dữ liệu nhiều người mà Trung xác nhận. Cần đối chiếu các mã khác, thời điểm xuất báo cáo và artifact tương ứng; không tự sửa metadata để biến báo cáo cũ thành báo cáo nhiều người.

`raw_captures.jsonl` hiện lưu snapshot telemetry khoảng 1 Hz, có HR/GSR/ACC/gyro. Tên raw không có nghĩa file đã chứa toàn bộ sóng RED/IR hoặc mẫu cảm biến ở tốc độ gốc.

### 3.2. Khi Trung gửi file

1. Kiểm tra file ở vị trí nhận trước, tính hash, đếm bản ghi; không ghi đè dữ liệu hiện có ngay.
2. Đọc cấu trúc, liệt kê mã người, thiết bị, phiên, nhãn, ngữ cảnh, khoảng thời gian và số mẫu. Chỉ báo cáo tổng hợp cần thiết.
3. Kiểm tra JSON lỗi, timestamp lùi/trùng, khoảng mất mẫu, đợt chồng lấn, trường thiếu và xung đột nhãn.
4. Đối chiếu với `captures_log.jsonl`, `device_dataset.csv`, báo cáo và model. Nếu thiếu bản đồng bộ, ghi rõ phần có thể tái tạo và phần chưa thể xác minh.
5. Xác nhận dữ liệu nhiều người nằm chung file hay ở nhiều thư mục/file. Giữ nguyên mã người đã có; không tự gán mọi mẫu về `REAL_P01`.
6. Không gộp mù quáng dữ liệu cũ và mới. Lập manifest gồm hash, nguồn, phiên bản định dạng và số bản ghi.
7. Chốt bản dữ liệu nguồn bất biến, rồi mới tạo dữ liệu xử lý ở thư mục riêng.
8. Báo kết quả kiểm kê và mức đủ dữ liệu trước khi thực hiện các thay đổi phụ thuộc dữ liệu.

Dữ liệu người tham gia, credential và cấu hình Wi-Fi local không đưa vào Git/PR. Không yêu cầu mật khẩu hoặc token trong chat.

## 4. Mốc đối chứng và tiêu chí không làm chậm hệ thống

### 4.1. Chốt bản đang dùng

- Ghi phiên bản nguồn, model/header, bộ lọc, cấu hình lấy mẫu và tham số đang được dùng.
- `843f743` là mốc nguồn đã merge; chưa được coi là bằng chứng ESP hiện đang chạy đúng commit này. Cần đối chiếu bản build/log khi đến bước phần cứng, không tự nạp trong bước chờ dữ liệu.
- Lưu riêng các chỉnh sửa local ảnh hưởng AI, tránh so sánh nhầm bản đã merge với bản đang làm dở.
- Chuẩn bị dữ liệu chạy lại cố định cho đứng yên, vận động, cử động nhẹ, thay đổi HR, hở tiếp xúc và mất mạng.

### 4.2. Đo trước khi thay đổi

| Mặt đánh giá | Cần đo |
|---|---|
| Thu cảm biến | Số mẫu, tuổi mẫu, khoảng trống lấy mẫu, lỗi I2C/ADC |
| HR | Thời gian có kết quả đầu, tỷ lệ có HR, độ trễ đổi mức, phục hồi sau cử động/mất tiếp xúc |
| AI | Thời gian tính, nhịp cập nhật, độ trễ chuyển trạng thái, báo nhầm/bỏ sót |
| Truyền live | Khoảng cách gói, độ trễ từng chặng, thời gian nối lại, backlog |
| Tài nguyên | Heap thấp nhất, stack, độ dài hàng đợi, CPU/thời gian vòng lấy mẫu |

Đo độ trễ đúng miền đồng hồ; không trừ thẳng timestamp monotonic ESP với UTC laptop khi chưa có ánh xạ thời gian.

Chỉ chốt ngân sách thời gian và dung lượng sau phép đo. Bản mới phải giữ hoặc cải thiện tỷ lệ có kết quả và độ đúng trên cùng dữ liệu, đồng thời không gây hồi quy đáng kể về độ trễ, mất mẫu hoặc báo nhầm.

## 5. Kế hoạch chín nhóm công việc

### 5.1. Nhóm 1 — Báo cáo AI đúng dữ liệu

**Nhánh:** `fix/ai-report-data-integrity`.

**Vấn đề đã xác nhận:** `AiReports.tsx` tự dựng HR/GSR/ACC bằng sin/cos khi không có lịch sử; lý do được suy từ xác suất. Thiếu ánh xạ giữa thời gian thiết bị và UTC của sự kiện.

**Thực hiện:**

- Bỏ sinh số đo/lý do thay thế trong báo cáo thật.
- Đọc cửa sổ lịch sử từ backend theo thiết bị, phiên, boot và lần suy luận.
- Giữ phân biệt số đo mới, HR duy trì tạm thời và khoảng không có dữ liệu.
- Lý do phải có nguồn từ model/quy tắc lúc suy luận. Chưa có thì không dựng lời giải thích.
- Phân biệt số gói telemetry với số kết quả suy luận độc lập.
- Giữ phân trang và các cột đã chốt; không thêm bố cục mới không cần thiết.

**File trọng tâm:** `frontend/src/pages/AiReports.tsx`, `frontend/src/api/reports.ts`, `backend/app/api/v1/events.py`, mô hình dữ liệu lịch sử.

**Nghiệm thu:** thiếu dữ liệu thì không sinh đường đo; F5/backend restart vẫn truy đúng lịch sử; lý do, mốc thời gian và model có thể kiểm chứng.

**Phụ thuộc:** phần lịch sử tối thiểu của nhóm 7.

**Cập nhật 02/12/2026:** đã triển khai code BE/FE và 7A cần thiết. Backend lưu snapshot bền, API truy đúng scope, frontend bỏ số đo/lý do giả và không dùng live buffer đoán giờ UTC. 178 test backend, 112 test frontend và build đạt. Chưa nghiệm thu ESP/trình duyệt thật. Firmware chưa có mã lần suy luận/mốc cửa sổ/giải thích nên các trường đó giữ chưa xác định; biểu đồ ghi rõ là **quan sát**, chưa nhận là đầu vào model đã xác minh. Xem [bàn giao nhóm 1](AI_REPORT_DATA_INTEGRITY.md).

### 5.2. Nhóm 2 — Đánh giá và tối ưu AI trên nhiều người

**Nhánh:** `feature/ai-multisubject-validation`.

**Thực hiện:**

- Dùng bộ dữ liệu đã kiểm kê đầy đủ, bảo toàn mã người và nhãn gốc.
- Tách hai mục tiêu: người đã biết ở phiên mới; người chưa từng xuất hiện trong train.
- Đánh giá giữ nguyên toàn bộ dữ liệu một người cho bài toán người mới. Với người đã biết, tách phiên/thời gian đúng mục tiêu cá nhân hóa.
- Các cửa sổ chồng lấn của cùng lượt không được rải qua train/test.
- Fit scaler/calibration/chọn ngưỡng trên tập phát triển; tập kiểm tra cuối được giữ riêng.
- So bản hiện tại với candidate trên cùng đầu vào và cùng điều kiện. Đánh giá cả pipeline thực thi, gồm lọc và quy tắc sau model.
- Báo theo từng người/ngữ cảnh: precision, recall, F1, tỷ lệ có kết quả, báo nhầm theo thời gian và độ trễ. Không chọn chỉ dựa accuracy tổng.
- Giữ nhãn stress/không stress riêng với các mức cảnh báo vừa/cao. Mức cảnh báo là chính sách hệ thống cho đến khi có dữ liệu chứng minh cách chia mức.
- Lưu model, dataset hash, phiên bản đặc trưng, cấu hình và báo cáo để tái hiện/rollback.

**File trọng tâm:** `scripts/train_device_calibration.py`, notebook ML, báo cáo/artifact trong `ai/models/`, bộ xuất header.

**Nghiệm thu:** có so sánh tái hiện được với mốc thực nghiệm; candidate chỉ được chọn khi đạt tiêu chí tổng thể, không đổi độ nhạy lấy một chỉ số đẹp.

**Phụ thuộc:** nhóm 3–4 và dữ liệu đầy đủ.

### 5.3. Nhóm 3 — Một đặc tả đặc trưng cho Python và ESP

**Cập nhật 02/12/2026:** đã khóa `edge-features-v1`, kiểm Python/C++ trên fixture và buffer giá trị thực, thêm replay pipeline và xác định khác biệt WESAD/capture cũ. Không sửa công thức HR/model đang dùng. Xem [bước 3 ML](ml/11-FEATURE-PIPELINE-PARITY.md); chưa coi CSV cũ đã tương thích để train chung hoặc đã tái hiện được tín hiệu đa tần số từ snapshot1Hz.

**Nhánh:** `fix/ai-feature-pipeline-parity`.

**Thực hiện:**

- Chốt nguồn, đơn vị, tần số, cửa sổ và cách xử lý thiếu cho từng đặc trưng.
- Viết Python tái hiện pipeline ESP hiện đang chạy tốt trước. Không sửa đồng loạt C++ để ép về công thức WESAD cũ.
- Đối chiếu riêng khác biệt GSR ADC tương đối, gia tốc được hiệu chỉnh/ghim tham chiếu, HR mới/duy trì và trọng số thống kê.
- Kiểm toàn bộ chuỗi: mẫu đầu vào → tiền xử lý → 36 đặc trưng → logit → điểm sau quy tắc → trạng thái.
- Kiểm bằng dữ liệu thực và ca biên, không chỉ cùng vector đặc trưng hoặc cùng trọng số.
- Gắn phiên bản bộ trích xuất vào dữ liệu và model; thay công thức phải tạo phiên bản mới và đánh giá trước khi áp dụng.
- Không gọi phép ánh xạ ADC tương đối là đo độ dẫn điện vật lý đã hiệu chuẩn.

**File trọng tâm:** `ai/src/feature_extraction/stress_features.py`, `backend/app/services/dataset_capture_service.py`, `edge_ai_inference.h`, script calibration và native harness.

**Nghiệm thu:** cùng đầu vào tạo ra kết quả Python/C++ tương đương trong sai số số học đã chốt; mọi khác biệt có giải thích và phiên bản.

### 5.4. Nhóm 4 — Thu dữ liệu có nhãn bền vững

**Nhánh:** `feature/reliable-labeled-capture`.

**Thực hiện:**

- Cắt cửa sổ theo timestamp, ghi nhận mẫu trùng, thiếu, khoảng gián đoạn và độ phủ.
- Tách việc thu khỏi trạng thái dự đoán hiện tại; giữ được đoạn khó kèm thông tin chất lượng để nghiên cứu.
- Lưu mã người, phiên, thiết bị, nguồn, nhãn/ngữ cảnh, firmware và model.
- Bộ đệm/lượt thu được quản lý phía backend; F5/đóng tab không làm mất lượt âm thầm.
- Có mã lượt thu và cơ chế idempotency khi thử lại; ghi mẫu/đặc trưng/nhật ký nhất quán.
- Có giới hạn bộ đệm và trạng thái rõ khi lưu chưa xong hoặc thiếu dữ liệu.
- Có cách xuất/nhập bộ dữ liệu đồng bộ giữa máy Trung và Tân, không gửi credential hoặc dữ liệu cá nhân lên Git.

**File trọng tâm:** API/service dataset capture, `useDatasetCapture.ts`, `DataLabelModal.tsx` và storage.

**Nghiệm thu:** không nhân đôi lượt khi retry, không mất dữ liệu âm thầm sau F5/mất mạng; cửa sổ dài thực tế bao nhiêu giây được phản ánh đúng.

### 5.5. Nhóm 5 — Cảnh báo giáo viên thống nhất và có xác nhận

**Nhánh:** `fix/teacher-alert-lifecycle`.

**Thực hiện:**

- Backend là nguồn trạng thái cảnh báo chính thức; frontend không tự khẳng định đã gửi từ bộ đếm local.
- Giữ chính sách thời gian hiện tại làm mốc; sửa việc tính khoảng mất dữ liệu thành thời gian mức cao liên tục.
- Ràng buộc thiết bị, phiên/boot, nguồn và tuổi dữ liệu. Luồng SYNTHETIC không tạo thông báo thật mặc định.
- Phân biệt: đã tạo, đang gửi, gửi thành công/thất bại, đã tiếp nhận và tạm hoãn.
- Lưu bền cảnh báo, xác nhận, chống trùng và trạng thái gửi lại có giới hạn.
- Không để tác vụ Telegram chặn MQTT/WS.
- Kiểm restart, reboot, đổi phiên, hết hạn phiên điện thoại, mất mạng và nhiều client.

**File trọng tâm:** `teacher_alert_service.py`, `alerts.py`, `PredictionPanel.tsx`, `TeacherMobile.tsx`, `stressTier.ts`, tích hợp telemetry.

**Nghiệm thu:** không báo duy trì liên tục qua khoảng mất gói; không nhầm dữ liệu thử thành cảnh báo thật; UI phản ánh đúng kết quả gửi và xác nhận.

### 5.6. Nhóm 6 — Phân quyền giáo viên

**Nhánh:** `feature/teacher-access-control`.

**Thực hiện:**

- Tách phiên giáo viên khỏi quyền operator/quản trị.
- Giáo viên chỉ xem phạm vi được giao và thực hiện tác vụ hỗ trợ được phép.
- API cấu hình, xóa dữ liệu, điều khiển thiết bị phải kiểm quyền ở backend.
- PIN ghép nối có hạn, giới hạn thử và hỗ trợ thu hồi phiên.
- Hoàn thiện đăng nhập/hết hạn trên điện thoại và chống truy cập chéo phạm vi thiết bị.
- Giữ bridge dev như tiện ích phát triển; không dùng nó thay cơ chế phân quyền của bản triển khai.

**File trọng tâm:** `security.py`, auth/alerts API, middleware ghép nối, trang điện thoại và tests quyền.

**Nghiệm thu:** cookie giáo viên không gọi được API quản trị hoặc thiết bị ngoài phạm vi; hết hạn/thu hồi có hiệu lực đúng thiết kế.

### 5.7. Nhóm 7 — Lịch sử, raw và hiệu năng backend

**Nhánh:** `feature/backend-measurement-history`.

Triển khai thành hai phần có thể review độc lập: **lịch sử tối thiểu cho báo cáo**, sau đó **raw đầy đủ và tối ưu vận hành**. Không phải chờ xong toàn bộ raw mới sửa được báo cáo.

**Thực hiện:**

- Lưu telemetry và kết quả suy luận với thiết bị, phiên/boot, mã suy luận, cửa sổ đầu vào, thời gian nhận và phiên bản.
- Phân biệt điểm model, điểm sau quy tắc và mức cảnh báo; lưu bằng chứng thật cần cho báo cáo.
- Hoàn thiện raw batch: khóa chống trùng, kiểm timeline, dữ liệu thiếu và đối chiếu khi kết thúc phiên.
- Giữ HTTP raw tách MQTT live theo kiến trúc đã chốt; hàng đợi hữu hạn, có thống kê rơi/lỗi.
- Cô lập client WebSocket chậm; không để phát tới một client giữ luồng nhận chung.
- Gom nhóm/phân trang báo cáo phù hợp khi dữ liệu lớn, bổ sung index theo truy vấn thực.
- Có chính sách lưu giữ, sao lưu/khôi phục và migration dữ liệu cũ.

**File trọng tâm:** `db/models.py`, migrations, `telemetry_service.py`, `raw_storage.py`, raw API, `events.py`, `websocket_manager.py`, firmware raw batching khi cần.

**Nghiệm thu:** truy lại được dữ liệu và model tạo ra cảnh báo; retry không nhân đôi raw; ghi/export raw không làm live chậm hơn mốc đối chứng.

### 5.8. Nhóm 8 — HR và AI phản hồi nhanh hơn

**Nhánh:** `perf/firmware-ai-latency`.

**Điểm xuất phát đọc từ code:** AI đang lấy EDA 4 Hz, ACC 10 Hz, HR 1 Hz, cửa sổ 60 giây, bước suy luận khoảng 10 giây. Đây là nhịp đầu vào AI, không đồng nghĩa tốc độ gốc của mọi driver.

**Thực hiện theo thứ tự:**

1. Đo riêng thời gian bắt HR, thời gian tính AI và thời gian truyền lên FE; xác định khâu gây chờ trước.
2. Chạy lại dữ liệu thực qua đúng bản hiện tại, gồm đứng yên, chuyển động nhẹ, thay đổi HR thật và nhiễu harmonic.
3. Tối ưu phần xử lý lặp/gây chờ đã đo được; giữ lấy mẫu và mạng độc lập, bộ đệm hữu hạn.
4. Thử bước AI 5 giây, rồi 2 giây nếu tài nguyên và kết quả cho phép; ban đầu giữ cửa sổ 60 giây.
5. Khi đổi nhịp suy luận, cảnh báo tính theo thời gian/dữ liệu thực; không đếm gói lặp thành nhiều bằng chứng độc lập.
6. Đánh giá Kalman về cả khử nhiễu và khả năng theo kịp mức HR mới. Không mặc định tăng số mẫu khóa lại hoặc tăng ngưỡng loại bỏ.
7. Thử phục hồi bằng phần cửa sổ còn mới và mask thiếu khi gián đoạn ngắn; kiểm riêng để không làm mẫu cũ bị coi là mới.
8. Nếu dùng HRV/RMSSD, kiểm lại RR theo từng nhịp hợp lệ, tránh lấy chuỗi snapshot thay chuỗi khoảng nhịp mà không đánh giá.
9. Kiểm CPU, heap/stack, tuổi mẫu, mất mẫu và cảm biến lỗi riêng lẻ khi mạng hoạt động.

**Nghiệm thu:** nhanh hơn ở khâu đã đo, giữ hoặc cải thiện tỷ lệ có HR và độ đúng trên cùng dữ liệu; không hồi quy đáng kể về báo nhầm/mất mẫu/tài nguyên. Candidate không đạt phải giữ được khả năng quay về baseline.

Không giảm cửa sổ hoặc thêm đầu ra từ cửa sổ chưa đủ dữ liệu mà chưa có đánh giá tương ứng. Không thay thuật toán chính chỉ để có một hướng mới.

### 5.9. Nhóm 9 — Frontend, triển khai và kiểm thử bàn giao

**Nhánh:** `chore/system-release-readiness`.

**Thực hiện:**

- Giữ bố cục bốn thẻ cảm biến, AI, sidebar và thiết kế đã được duyệt.
- Đồng bộ trạng thái và bộ đếm bằng dữ liệu chính thức từ ESP/backend; giữ rõ HR mới/duy trì/mất mẫu.
- Reset AI phân biệt đã gửi yêu cầu và ESP đã thực hiện; F5/reconnect không tự đặt lại pipeline đang chạy.
- Hoàn thiện mất mạng/thử lại, lỗi gửi/lưu, typography, focus bàn phím và modal.
- Hoàn thiện bản build LAN cho laptop/điện thoại, API/WS proxy và đăng nhập; không chỉ chạy được nhờ Vite dev.
- Dọn module MQTT/cấu hình cũ sau khi kiểm tra nơi dùng. Không xóa source hoặc dữ liệu chỉ dựa tên file cũ.
- Gắn phiên bản firmware/model/bộ đặc trưng và ghi được build thực tế. Cập nhật tài liệu lệch.
- Tách unit test bằng fixture khỏi bài nghiên cứu cần dataset local; môi trường thiếu một phần dữ liệu phải báo rõ.
- Kiểm đầu cuối, chạy dài, nhiều client, restart từng dịch vụ, đổi mạng và phục hồi.

**Nghiệm thu:** hai máy chạy cùng quy trình rõ ràng; live tự phục hồi; báo cáo/cảnh báo đúng dữ liệu; có hướng dẫn vận hành và ma trận PASS/FAIL/NOT_RUN.

## 6. Thứ tự và quản lý nhánh

```text
Nhận dữ liệu + chốt baseline
          ↓
7A. Lịch sử tối thiểu → 1. Báo cáo đúng dữ liệu
          ↓
4. Thu có nhãn → 3. Đồng nhất đặc trưng
          ↓
2. Đánh giá AI + 8. Tối ưu tốc độ
          ↓
5. Cảnh báo + 6. Phân quyền
          ↓
7B. Hoàn tất raw/hiệu năng và 9. Nghiệm thu toàn hệ thống
```

- Phần raw của 7B có thể làm sớm khi cần dữ liệu đúng tần số cho nhóm 3/8; đánh giá phụ thuộc bằng kiểm kê thực tế, không chờ đến cuối một cách máy móc.
- Mỗi nhánh có phạm vi rõ, kiểm thử phù hợp, PR vào `dev`. Không push trực tiếp `dev/main`.
- Khi nhánh sau phụ thuộc nhánh trước, tạo từ `dev` đã nhận thay đổi; tránh chồng các nhánh đang sửa cùng file.
- Commit mới mô tả ngắn bằng tiếng Việt. Không sửa lại lịch sử cũ chỉ để đổi tên/ngôn ngữ.
- Không nạp firmware hoặc tuyên bố hardware PASS chỉ từ kết quả compile/native/CI.

## 7. Bảng theo dõi

| Mã | Việc | Trạng thái | Điều kiện tiếp tục |
|---|---|---|---|
| D0 | Nhận và kiểm kê dữ liệu nhiều người | ĐÃ KIỂM KÊ VÀ TÁI TẠO RIÊNG | Bộ 15 mã/49 đợt/8.971 snapshot/715 cửa sổ đã khớp raw/log/CSV; giữ canonical cũ. Xem [bộ đối chiếu](ml/09-DEVICE-DATA-REBUILD.md). |
| B0 | Chốt baseline nguồn/model/thiết bị | ĐÃ CHỤP NGUỒN/MODEL; CHƯA ĐO THIẾT BỊ | Có hash và bản chụp mã nguồn/model gồm thay đổi local; chưa xác minh binary nạp hoặc đo độ trễ/độ đúng trên ESP. |
| 1 | Báo cáo AI | ĐÃ TRIỂN KHAI BE/FE, CHƯA NGHIỆM THU ESP | Test/build đạt; metadata lần suy luận/cửa sổ chưa có từ firmware nên không tự suy ra. Xem bàn giao nhóm 1. |
| 2 | Đánh giá AI nhiều người | CHƯA TRIỂN KHAI | D0, đặc trưng và cách chia tập đúng |
| 3 | Đồng nhất đặc trưng | CHƯA TRIỂN KHAI | D0/B0, dữ liệu kiểm thử tương ứng |
| 4 | Thu có nhãn bền vững | CHƯA TRIỂN KHAI | Chốt format và cách quản lý lượt |
| 5 | Cảnh báo giáo viên | CÓ CODE LOCAL, CHƯA HOÀN THIỆN | Tách phạm vi local; chốt hợp đồng trạng thái |
| 6 | Phân quyền giáo viên | CÓ GHÉP PIN LOCAL, CHƯA TÁCH QUYỀN | Chốt vai trò và phạm vi thiết bị |
| 7 | Lịch sử/raw/hiệu năng BE | ĐÃ CÓ 7A CHO BÁO CÁO; 7B CHƯA HOÀN THIỆN | Snapshot bền và SQLite v2 có backup; raw đầy đủ, retention/hiệu năng dài hạn còn theo kế hoạch. |
| 8 | Tối ưu tốc độ HR/AI | CHƯA TRIỂN KHAI | B0 và bộ replay/đo đối chứng |
| 9 | Bàn giao hệ thống | CHƯA TRIỂN KHAI | Các phần nền đã tích hợp |

Mỗi lần cập nhật ghi: ngày, commit/nhánh, việc đã làm, lệnh/kết quả, phần chưa kiểm và bước tiếp. Không đổi trạng thái hoàn tất chỉ vì đã viết code.

## 8. Bằng chứng rà soát đã có

- Sau đồng bộ local: backend 169 test đạt; frontend 109 test đạt và build thành công.
- Native C++: 13 ca WESAD/Kalman/cảnh báo local, hybrid inference và 512 vector giả lập kiểm export parity đạt. Vector giả lập không thay đo độ chính xác trên người.
- Test calibration local: 1 lỗi, 2 đạt; lỗi do có nhật ký nhưng thiếu `raw_captures.jsonl`. CI có thể skip bài dataset khi thiếu file local; không được lấy CI xanh thay bằng chứng dataset đầy đủ.
- Đã tái hiện trong bộ nhớ: hai gói mức cao cách nhau 30 giây vẫn tạo cảnh báo duy trì; SYNTHETIC có thể tạo cảnh báo gửi thật nếu bật cấu hình. Khi kiểm đã chặn hoàn toàn việc gửi thông báo.
- Đã tái hiện: cùng 60 mẫu trải trên 59 giây hay 118 giây cho bộ đặc trưng capture như nhau ở bản hiện tại.
- Đã xác nhận: trang báo cáo sinh 23 điểm dù không có mẫu live/lưu, và dựng lý do từ xác suất.
- Báo cáo artifact hybrid hiện có: F1 stress khoảng 69,74% theo phiên và 48,15% theo chia thời gian. Đây là số liệu của báo cáo đang lưu, chưa đại diện toàn bộ thực nghiệm nhiều người hoặc pipeline sau quy tắc trên ESP.
- Lượt rà soát dựa trên source, test và render kiểm chứng; chưa đo phần cứng hoặc nghiệm thu trực quan trên điện thoại/trình duyệt thật.
- Ngày 02/12/2026, nhánh `chore/device-dataset-rebuild`: đã tạo bộ đối chiếu riêng từ raw, 49 nhật ký/715 dòng CSV và manifest cửa sổ; giữ đủ đoạn ngắn/thiếu/gap. 15 test tái tạo + 4 test capture backend đạt. Chạy lặp không ghi lại; nguồn/canonical/model cũ không đổi. Chi tiết và lệnh tại [báo cáo tái tạo](ml/09-DEVICE-DATA-REBUILD.md). Không train/nạp firmware/gửi cảnh báo.
- Cùng ngày, nhánh `fix/ai-report-data-integrity`: 178 test backend, 112 test frontend, build đạt. Đã kiểm migration/backup/rollback, DB reopen, chống trùng, không trộn scope, gap/null và DOM request tới muộn/remount. Bộ đối chiếu dữ liệu vẫn kiểm được. Trình duyệt tích hợp không khả dụng; chưa chạy phần cứng/CI remote hoặc migration DB đang dùng. Xem [bàn giao nhóm 1](AI_REPORT_DATA_INTEGRITY.md).

## 9. Hướng dẫn tiếp tục sau compact/đổi hội thoại

1. Đọc tài liệu này trước; kiểm tra Git/status thực tế vì nhánh và stash có thể đã đổi.
2. Giữ nguyên thay đổi chưa commit và các file local chứa credential.
3. Raw đã được gửi ở root; đọc báo cáo tiếp nhận và manifest local. Không kiểm kê lại từ đầu nếu hash chưa đổi.
4. D0/B0 đã tái tạo riêng và chụp nguồn/model theo [báo cáo tái tạo](ml/09-DEVICE-DATA-REBUILD.md). Nhóm 1/7A có code và kiểm thử theo [bàn giao nhóm 1](AI_REPORT_DATA_INTEGRITY.md), còn nghiệm thu thực tế và metadata suy luận phía firmware. Không dùng lẫn bộ mới với canonical cũ, không tự thay model/nạp firmware. Bước tiếp theo theo bảng phụ thuộc và yêu cầu mới của Trung.
5. Tiếp tục theo yêu cầu mới của Trung và bảng phụ thuộc; không lặp lại kết luận sai rằng chỉ có một người, không tự huấn luyện/nạp bản mới trước khi xác định đúng baseline và dữ liệu.
