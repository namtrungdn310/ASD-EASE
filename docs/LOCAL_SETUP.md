# Cài trên laptop Windows mới

Bản bàn giao ngày 05/12/2026. Không sao chép `.env`, credential, khóa HTTPS hoặc dữ liệu người tham gia từ laptop cũ. Model đã nằm trong mã firmware; chạy demo không cần dataset hoặc huấn luyện lại.

## 1. Công cụ và mã nguồn

Cài các công cụ còn thiếu bằng PowerShell:

```powershell
winget install --exact --id Git.Git --source winget
winget install --exact --id OpenJS.NodeJS.22 --source winget
winget install --exact --id Python.Python.3.12 --source winget
winget install --exact --id Docker.DockerDesktop --source winget
```

Docker cần WSL 2 và ảo hóa. Nếu thiếu, chạy `wsl --install --no-distribution` và `wsl --update` bằng PowerShell quản trị; khởi động lại Windows khi được yêu cầu. Mở lại VS Code để nhận PATH mới, mở Docker Desktop và chờ Engine running. Repo riêng tư cần chủ repo mời tài khoản GitHub làm collaborator trước.

```powershell
git clone --branch dev https://github.com/namtrungdn310/ASD-EASE.git
cd ASD-EASE
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r scripts/requirements-local.txt
.\.venv\Scripts\python.exe -m pip install platformio==6.2.0 pyserial
```

Không cần kích hoạt .venv. Nếu PowerShell chặn npm.ps1, dùng `npm.cmd` thay `npm`, hoặc chạy `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned` một lần.

## 2. LAN và ESP

Laptop/ESP dùng mạng có thể liên lạc trực tiếp, ESP cần Wi-Fi 2,4 GHz. Wi-Fi yêu cầu đăng nhập trên trang web hoặc bật AP isolation có thể không dùng được; dùng hotspot laptop hoặc router riêng.

Chạy lần đầu:

```powershell
npm.cmd run dev
```

Lệnh tự cài dependency frontend theo lockfile, tạo credential riêng cho laptop, sinh `ai/edge_firmware/include/network_config.h`, bật broker/backend và mở Dashboard. Không tự nạp ESP.

Nếu có nhiều card mạng và chưa chọn được IP, chép `network_config.example.h` sang `network_config.h` khi chưa có file local, dùng `ipconfig` đọc IPv4 trên mạng ESP sẽ nối; điền `MQTT_BROKER_HOST` bằng IP đó rồi chạy lại.

Điền `WIFI_SSID`, `WIFI_PASSWORD` trong header local. Giữ `MQTT_DEVICE_ID` đúng thiết bị đã đăng ký. Launcher tự đồng bộ IP, tài khoản MQTT và HTTP token, không tự đổi SSID/mật khẩu Wi-Fi.

Cắm ESP bằng cáp truyền dữ liệu. Giữ terminal web đang chạy, mở terminal thứ hai tại root repo:

```powershell
npm.cmd run device:flash
```

Lệnh này mới build/nạp cấu hình mới. Nếu Windows không thấy ESP, kiểm cáp/cổng USB và `.\.venv\Scripts\python.exe -m serial.tools.list_ports -v`. Không chọn cổng Bluetooth. Giữ nguyên dây cảm biến; USB nạp/log/cấp nguồn, dữ liệu lên web đi qua Wi-Fi/MQTT.

Ở Dashboard chọn thiết bị → Kết nối. Mỗi lần bấm kết nối thủ công mở lượt mới; chờ ESP xác nhận và hiệu chuẩn 60 giây. Sau đó AI dùng cửa sổ 60 giây, cập nhật mỗi 10 giây. Mất tiếp xúc có 5 giây chờ; đó là thời gian thật trên ESP, không được kéo dài khi tải lại trang.

Nếu LAN bị tường lửa chặn, dùng phần Cho phép kết nối LAN trong Hướng dẫn; chỉ mở cổng trên interface/subnet được chọn. Không tắt tường lửa toàn máy.

## 3. Điện thoại và thông báo

Trong Dashboard mở Điện thoại. Nếu chưa thiết lập, nhập email → Sinh lệnh. Email có thể dùng chung cho nhiều laptop; mỗi laptop có bộ khóa riêng. Dừng launcher bằng Ctrl+C, chạy lệnh thiết lập rồi mở lại:

```powershell
npm.cmd run pwa:setup -- --contact "email-cua-ban@example.com"
npm.cmd run dev
```

Terminal in địa chỉ tải CA và PWA HTTPS theo tên `.local` cố định. Cài CA, bật tin cậy và thêm PWA lên màn hình chính theo mục iPhone/Android tại [hướng dẫn HTTPS/PWA](integration/PWA-SETUP.md) hoặc bản [hướng dẫn HTML ngoại tuyến](../frontend/public/huong-dan.html). Không dùng localhost trên điện thoại; không chép khóa riêng sang điện thoại.

Tạo QR/PIN mới ở Điện thoại trên laptop và ghép trong ứng dụng điện thoại. Bật thông báo, cho phép quyền hệ điều hành. Chuông trong trang cần được trình duyệt cho phép; nếu hiện nút Bật chuông báo, chạm một lần. Mức Cần theo dõi duy trì đủ 10 giây và có hai kết quả AI xác nhận mới phát cảnh báo; phần mềm không tự tạo kết quả AI để thử chuông.

Giữ laptop/ESP/điện thoại cùng LAN và laptop đang chạy. PWA không phải dịch vụ cloud: laptop ngủ/tắt hoặc điện thoại rời LAN sẽ không nhận dữ liệu trực tiếp. Thông báo khi khóa màn hình còn cần Internet tới dịch vụ push Apple/Google, quyền thông báo và thiết lập thiết bị phù hợp.

## 4. Dùng lại và đổi máy/mạng

- Hằng ngày: mở Docker Desktop, bật LAN/hotspot và ESP, chạy `npm.cmd run dev`, bấm Kết nối.
- Sửa Wi-Fi/IP/credential hoặc firmware: chạy `npm.cmd run device:flash` trước khi thử lại. Nút Kết nối không nạp firmware.
- Đổi mạng trên cùng laptop: launcher cập nhật IP và chứng chỉ cho tên `.local` đang có; giữ CA/khóa local. Nếu mạng không phân giải mDNS, kiểm mạng trước khi thay chứng chỉ.
- Đổi laptop: setup lại credential/HTTPS và nạp ESP theo laptop mới; điện thoại cần tin cậy CA của laptop mới và ghép lại bằng PIN mới.
- Có bản giao diện mới: PWA hiện Cập nhật; không cần xóa ứng dụng hoặc dữ liệu.
- Chẩn đoán HTTPS: `npm.cmd run pwa:doctor`. Dừng riêng dịch vụ dự án: `npm.cmd run dev:stop`.

Cổng launcher mặc định: web 5173, API loopback 8002, HTTP raw LAN 8003, MQTT LAN 1883, PWA HTTPS 8443, tải CA 8444, mDNS UDP 5353. Chỉ chạy một launcher trên laptop. Raw, nhãn, credential và chứng chỉ local đều không đưa vào Git.
