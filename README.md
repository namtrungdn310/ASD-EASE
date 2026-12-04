# Vòng tay Edge AI hỗ trợ nghiên cứu trạng thái cần chú ý ở học sinh ASD

Đây là nguyên mẫu nghiên cứu kỹ thuật, **không phải thiết bị y tế**; không chẩn đoán lo âu, ASD hoặc tình trạng y khoa/tâm thần. ATTENTION chỉ mô tả kết quả theo tiêu chí kỹ thuật.

## Hệ thống mục tiêu

ESP32-S3 Super Mini tự xử lý tín hiệu, kiểm tra chất lượng, tạo mức nền/đặc trưng, chạy mô hình và quyết định trạng thái. Laptop chỉ nhận/lưu và hiển thị trên LAN; không cần Internet hoặc USB truyền dữ liệu khi thi đấu.

MQTT dùng cho telemetry/điều khiển, HTTP cho raw, WebSocket cho Dashboard. Điện thoại có PWA HTTPS riêng, cùng backend, báo cáo và trạng thái xác nhận cảnh báo.

## Cấu trúc

- backend/: FastAPI, SQLite, nhận file raw và WebSocket.
- frontend/: dashboard React/TypeScript/Vite/Tailwind/Recharts.
- ai/: giả lập, nghiên cứu và firmware tại ai/edge_firmware/.
- docs/: đặc tả, kiến trúc, kế hoạch và tiến độ.

Chỉ có ba thư mục mã nguồn backend, frontend, ai. Công nghệ chính: Python3.12, FastAPI/Pydantic/SQLAlchemy, React/TypeScript, NumPy/matplotlib, Arduino/PlatformIO và Docker Compose.

## Làm việc

USB dùng khi phát triển/nạp/xem log. Thu nghiên cứu gửi raw để xử lý trên máy. Khi thi đấu, ESP32 dùng pin và tự suy luận.

Mỗi việc có nhánh feature/*, fix/*, docs/* hoặc chore/* → PR vào dev. Bản ổn định dùng PRdev → main. Không push trực tiếp; Tân cần Trung review, PR của Trung chỉ dùng ngoại lệ sau đủ CI, cập nhật và không xung đột.

Xem [Git/GitHub](docs/GIT_WORKFLOW.md), [10 nhánh tích hợp](docs/integration/README.md), [tiến độ nhánh](docs/integration/PROGRESS.md).

## Chạy thử

Laptop mới: làm theo [cài đặt từ đầu](docs/LOCAL_SETUP.md), hoặc mở [bản hướng dẫn HTML](frontend/public/huong-dan.html) sau khi clone. Trong Dashboard có mục **Hướng dẫn** dưới **Báo cáo**. Phần điện thoại xem [HTTPS/PWA](docs/integration/PWA-SETUP.md).

Chạy local cho Trung/Tân: mở Docker Desktop rồi dùng `npm run dev` ở root hoặc frontend. Lệnh bật broker/backend và mở Dashboard; chọn thiết bị rồi bấm **Kết nối** để bắt đầu theo dõi. Dashboard không tự build/nạp ESP. Khi cần nạp firmware qua USB, chạy `npm run device:flash` ở root. Xem [luồng chạy và thiết lập](docs/integration/05-ONE-COMMAND-DEV.md).

Đọc [cài đặt local](docs/LOCAL_SETUP.md). Cần Docker Desktop/Compose; chạy trực tiếp cần Python3.12+, Node22+ và PlatformIO.

```bash
npm run dev
```

Dashboard: <http://localhost:5173>. Launcher dùng API health <http://localhost:8002/api/v1/health> và OpenAPI <http://localhost:8002/docs>.

Launcher tự tạo credential và đăng nhập local; người dùng chọn thiết bị rồi bấm Kết nối. ESP dùng IP LAN laptop. Lần đầu hoặc khi đổi cấu hình Wi-Fi cần nạp lại bằng `npm run device:flash`.

## Chạy thiết bị giả lập

Sau khi backend/frontend đã chạy, thiết bị giả MQTT:

```bash
python -m ai.simulator.mqtt_device --credentials infra/mosquitto/local/simulator.json
```

Đầu ra luôn là SYNTHETIC TEST DATA, không phải dữ liệu người thật/bằng chứng khoa học. Simulator HTTP cũ cần registry transport=http và token theo [hướng dẫn](docs/integration/04-SETUP.md). Xem [đặc tả giả lập](docs/SYNTHETIC_DATA_SPEC.md).

## Kiểm tra

PowerShell tại thư mục gốc, sau khi đã có .venv và dependencies:

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m pytest -q
Pop-Location
Push-Location ai
..\.venv\Scripts\python.exe -m pytest -q
Pop-Location
npm --prefix frontend test
npm --prefix frontend run build
docker compose config --quiet
.\.venv\Scripts\python.exe docs/contracts/check_examples.py
.\.venv\Scripts\python.exe .github/scripts/check-mock-transport.py
.\.venv\Scripts\python.exe scripts/check_mqtt_integration.py
```

Firmware build trên máy, không trong Docker:

```powershell
.\.venv\Scripts\pio.exe run -d ai/edge_firmware
```

Profile build ESP32-S3 là cấu hình tạm, không chứng minh board/cảm biến hoạt động.

## Đang ở đâu?

Bản bàn giao 05/12/2026 dùng model `shared_lr_all15_wesad_v2`, firmware shared32, cửa sổ 60 giây/cập nhật 10 giây. Có Dashboard, báo cáo theo ngày/tháng, gán nhãn sau hiệu chuẩn, PWA điện thoại và đồng bộ xác nhận hỗ trợ. Xem [nhật ký PWA](docs/integration/PWA-IMPLEMENTATION-LOG.md) và [API](docs/API_CONTRACT.md). Khả năng đo HR thực tế và chất lượng mô hình vẫn cần đối chiếu khi nghiệm thu; CI không thay kiểm tra trên người đeo.

## Riêng tư

Chỉ dùng ID giả danh. Không đưa tên học sinh, dữ liệu người tham gia, chú thích riêng tư hoặc thông tin Wi-Fi/token lên Git. Không diễn giải HR/GSR/chuyển động như chẩn đoán lo âu.
