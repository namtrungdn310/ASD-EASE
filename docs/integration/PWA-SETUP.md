# PWA giáo viên trên Wi-Fi nội bộ

Ngày 03/12/2026. Dashboard laptop giữ `http://localhost:5173`. Điện thoại dùng bản React đã build qua HTTPS riêng, cùng backend và cùng mã cảnh báo. Không cần Telegram hay MQTT Explorer.

## 1. Chuẩn bị từng laptop

Sau khi clone, hoàn tất setup Python/Node/Docker và cấu hình ESP theo [hướng dẫn chạy local](05-ONE-COMMAND-DEV.md). Mỗi máy dùng credential local riêng. Máy mới chưa có thư viện backend thì cài:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m pip install -r scripts/requirements-local.txt
```

Kết nối laptop, ESP và điện thoại vào LAN có thể truy cập nhau. Mở Docker Desktop. Chạy `npm run dev` một lần để tạo cấu hình broker/backend local, rồi Ctrl+C trước khi setup PWA.

## 2. Tạo HTTPS và khóa Web Push

Trang **Hướng dẫn**, ngay dưới **Báo cáo** trên sidebar, giữ sáu mục ngắn: công cụ, mã nguồn, thư viện, cho phép npm.ps1, kết nối LAN và cài ứng dụng điện thoại. Mục 03 cài đủ thư viện; mục 04 chỉ giữ lệnh RemoteSigned ở phạm vi CurrentUser khi npm.ps1 bị chặn, không có hướng dẫn mở web/nạp ESP. Lệnh HTTPS/PWA nằm riêng trong khung **Điện thoại**; sinh lệnh trước, Ctrl+C ở terminal đang chạy web, thiết lập rồi chạy lại web. Mục 05 có lệnh tường lửa tùy chọn, giới hạn card mạng/IP/subnet và hỗ trợ cả profile Public, không đổi profile mạng; dùng các cổng mặc định, sửa khi cấu hình khác. Có thể tải bản HTML ngay đầu trang để gửi sang laptop mới và mở bằng trình duyệt khi chưa cài công cụ.

Khung **Điện thoại** trên laptop tự kiểm tra cấu hình local, chứng chỉ CA/server còn hạn và khóa phù hợp. Nếu chưa có thiết lập hoặc tệp không đầy đủ, khung chỉ hiện **Nhập email** và nút **Sinh lệnh**; chưa tạo QR/PIN hay hiện danh sách đã ghép. Bấm trực tiếp từng dòng lệnh để sao chép riêng. Khung chỉ sinh hai lệnh: `pwa:setup` và `npm run dev`; không lặp lại bước cài thư viện trong trang Hướng dẫn. Không có nút sao chép riêng hoặc khung chẩn đoán bổ sung. Giao diện dùng chung kích thước, font và viền của khung Điện thoại; không tự thực thi lệnh, cài chứng chỉ hoặc mở firewall.

Khi thiết lập hợp lệ, dưới tiêu đề hiện **Đã thiết lập HTTPS/PWA trên laptop này**, rồi mới có **Ghép nối / Đã ghép**. Đây là xác nhận cấu hình laptop; không có nghĩa điện thoại đã tin CA hoặc đã cấp quyền thông báo. Nếu backend đang dùng địa chỉ cũ, khung yêu cầu chạy lại `npm run dev` thay vì đưa QR sai. Endpoint kiểm tra local chỉ nhận yêu cầu cùng origin từ localhost, không trả email, khóa hoặc nội dung chứng chỉ.

Thay email ví dụ bằng email liên hệ của nhóm:

```powershell
npm run pwa:setup -- --contact ten-cua-ban@example.com
npm run dev
```

Một email dùng được trên nhiều laptop. Không cần mật khẩu email, tài khoản Apple Developer hay dịch vụ gửi email. Mỗi laptop tự tạo CA, chứng chỉ server và khóa VAPID riêng trong `infra/pwa/local/`; thư mục này bị Git bỏ qua. Không sao chép thư mục khóa giữa các máy.

Máy mới dùng tên cố định `https://asd-ease-<mã-máy>.local:8443/#teacher`. Tên được sinh và lưu một lần, không đổi theo Wi-Fi/IP. Cổng tải CA vẫn dùng `http://IP-LAPTOP:8444/ca.cer`. Chạy lại setup giữ nguyên CA/VAPID/email/tên máy; tái sử dụng chứng chỉ server nếu còn phù hợp.

Máy đã có PWA theo IP giữ origin IP cũ khi nâng cấp. Trước hết chạy `npm run dev`, thử **Tên PWA cố định** được terminal in trên Safari iPhone. Nếu mở được không lỗi chứng chỉ: dừng launcher, chạy `npm run pwa:setup -- --use-hostname`, rồi chạy lại `npm run dev`. Không cần cài lại CA.

Khi chuyển từ IP sang tên cố định, thêm PWA theo địa chỉ mới và ghép/cấp quyền thông báo một lần. Trước khi bỏ biểu tượng cũ, dùng **Ngắt ghép nối** trong ứng dụng cũ để tránh đăng ký nhận thông báo trùng; không thu hồi phiên điện thoại khác.

Chưa có email thật thì phần Web Push chưa cấu hình trên máy. Code/build vẫn kiểm tra được, Dashboard cũ vẫn chạy.

## 3. Cho iPhone tin HTTPS local — mỗi laptop một lần

Chỉ làm trên laptop demo của nhóm. Không dùng thao tác bỏ qua cảnh báo chứng chỉ để thay cho việc tin CA.

1. Trên Safari iPhone, mở địa chỉ tải CA được terminal in ra, chọn Cho phép tải cấu hình.
2. Vào **Cài đặt → Cài đặt chung → VPN & Quản lý thiết bị**, mở cấu hình `ASD-EASE Local CA - tên laptop`, kiểm tra đúng CA rồi cài đặt.
3. Vào **Cài đặt → Cài đặt chung → Giới thiệu → Cài đặt tin cậy chứng nhận**, bật tin cậy đầy đủ cho CA đó. Tên mục có thể khác theo ngôn ngữ/iOS.
4. Mở địa chỉ HTTPS PWA từ terminal. Trang phải mở được mà không còn lỗi chứng chỉ. Đối chiếu dấu vân tay CA với terminal khi xem chi tiết chứng chỉ; chỉ `ca.cer` là tệp công khai, không chuyển `ca-key.pem`.

Apple yêu cầu bật tin cậy SSL/TLS riêng cho chứng chỉ cài thủ công: [hướng dẫn Apple](https://support.apple.com/en-ie/102390).

## 4. Cài ứng dụng và ghép nối

1. Safari mở **địa chỉ PWA theo tên cố định** mà terminal in, chọn **Chia sẻ → Thêm vào Màn hình chính**. Nếu iOS có **Mở dưới dạng ứng dụng web**, bật lên.
2. Mở ASD-EASE từ biểu tượng vừa thêm.
3. Trên laptop, chọn thiết bị rồi mở **Điện thoại → Ghép nối → Sao chép liên kết**. Chuyển liên kết đó sang điện thoại và dán trong ô **Liên kết ghép nối** của PWA; PIN trong liên kết được điền tự động. Nếu mở QR trong Safari, vẫn có thể phải ghép lại bên PWA do phiên đăng nhập tách biệt. Dùng liên kết đang hiển thị mới nhất, không dùng lại mã đã tiêu thụ.
4. Bấm **Kết nối điện thoại**. Mã một lần có hạn 5 phút, chỉ cấp quyền cho thiết bị được chọn trên laptop.
5. Bấm **Bật thông báo** trong PWA, chọn Cho phép trên hộp thoại iOS. Quyền phải do người dùng chủ động cấp. iPhone cần iOS 16.4 trở lên và ứng dụng trên màn hình chính: [tài liệu WebKit](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/).

Không dùng PIN đơn lẻ để dò phiên khác: cần cả liên kết có `pair_id` và PIN đúng. Liên kết ghép nối chứa quyền truy cập một lần; chỉ gửi cho người được phép theo dõi.

Khung Ghép nối đếm ngược `05:00 → 00:00`. Hết hạn tự tạo mã mới; khi backend xác nhận mã đã dùng hoặc bị khóa, khung cũng tự cập nhật QR/liên kết/PIN, kiểm tra mỗi 3 giây. Chuyển sang Đã ghép, ẩn tab trình duyệt hoặc đóng khung thì ngừng tự cập nhật; quay lại kiểm tra thời hạn thực, không đếm tiếp từ thời gian cũ. Lỗi tạo mã hiện Thử lại, không lặp yêu cầu liên tục. Nút Đổi mã vẫn có để hủy mã hiện tại; backend vô hiệu hóa mã được thay mà không thu hồi quyền điện thoại đã ghép. Endpoint trạng thái chỉ dành người vận hành, không trả PIN hoặc giá trị băm.

## 5. Dùng hằng ngày

Mở Docker Desktop, bật ESP đúng Wi-Fi và chạy `npm run dev`. Laptop bấm Kết nối như trước. Điện thoại mở PWA đã cài; phiên giáo viên và đăng ký thông báo được giữ tối đa 7 ngày, trừ khi bị thu hồi/ngắt ghép nối. Phiên hết hạn thì tạo liên kết mới, ghép lại rồi bật thông báo.

- **Laptop:** giữ Dashboard và cảnh báo trực quan hiện có, xác nhận hỗ trợ đồng bộ về backend.
- **Điện thoại đang mở:** sau khi xác nhận đã bật thông báo, ứng dụng tự chuẩn bị chuông ở mọi trang. Chỉ hiện **Chuông: Đang bật** khi bộ phát đang chạy và file chuông đã giải mã. Tải file và kích hoạt âm thanh được xử lý riêng; tải chậm không bị báo nhầm lỗi sau 4 giây. Khi trở lại ứng dụng, hệ thống thử khôi phục mà không cần đổi trang. Nếu iOS vẫn yêu cầu thao tác, chạm **Bật chuông báo** hoặc chạm trong trang. Tắt thủ công được giữ trong lần mở hiện tại. Không phát tiếng thử; chỉ cảnh báo đã xác nhận mới phát chuông. Lỗi tải/giải mã thật vẫn hiển thị. Trạng thái bộ phát chưa chứng minh loa có tiếng: còn phụ thuộc âm lượng và đường phát trên điện thoại.
- **Khóa màn hình/đóng giao diện:** Web Push qua dịch vụ Apple/Google/Mozilla. Đăng ký thành công không phải bằng chứng một thông báo cụ thể đã đến điện thoại. Khi chạm thông báo, ứng dụng mở đúng thiết bị và tải lại trạng thái/ACK hiện tại.
- **Mất kết nối:** số đo mới quá 5 giây không được trình bày như đang live. Trang offline không chứa số đo/cảnh báo cũ.
- **Sửa giao diện:** launcher tự build bản điện thoại sau khi lưu. Khi build thành công, PWA đang mở phát hiện trong tối đa khoảng 30 giây hoặc khi trở lại foreground, hiện **Có bản cập nhật → Cập nhật**. Không cài lại PWA/ghép nối/nạp ESP vì thay UI. Đang có cảnh báo chờ xử lý thì xử lý trước; sau reload có thể cần bật lại chuông trong trang do quy định âm thanh iOS.
- **Build lỗi:** giữ bản điện thoại tốt trước đó và báo lỗi trên terminal; không đưa bản dở lên điện thoại. Sửa config Vite/dependency/biến môi trường hoặc code launcher thì chạy lại `npm run dev`.

Nếu bản PWA cũ báo **Chưa cập nhật được**, đóng hẳn ứng dụng bằng trình chuyển đổi ứng dụng trên điện thoại rồi mở lại từ biểu tượng. Không chỉ về màn hình chính, không xóa ứng dụng/CA/ghép nối. Trang điều hướng lấy HTML mới từ mạng; nút cập nhật mới kiểm tra HTML và build ID trước khi chuyển trang, không đợi `controllerchange` của service worker. Cookie và đăng ký push được giữ; sau tải lại ứng dụng tự chuẩn bị chuông; nếu iOS yêu cầu thao tác thì chạm ngay trong trang, không cần đổi tab.

Laptop/backend/gateway phải tiếp tục chạy, không sleep; cả bên gửi và điện thoại cần Internet tới dịch vụ push dù trang chạy trong LAN. Focus, quyền âm thanh, chế độ im lặng và hệ điều hành quyết định âm/rung. Không hứa chuông lặp nền như chuông JavaScript khi trang đang mở. Force-quit ứng dụng, mất mạng hoặc quyền bị tắt có thể ảnh hưởng giao nhận; phải nghiệm thu trên điện thoại thật.

## 6. Đổi mạng hoặc đổi laptop

- Đổi Wi-Fi: laptop/điện thoại/ESP vào LAN có thể truy cập nhau, chạy lại `npm run dev`; tên `.local` vẫn giữ nguyên, được công bố tới IP mới. Không chuyển mạng toàn hệ thống giữa lúc đang đo mà không restart launcher.
- ESP là phần riêng: nếu SSID/mật khẩu/IP broker trong `network_config.h` đổi thì vẫn cần `npm run device:flash`. Địa chỉ web cố định không tự sửa firmware đã nạp.
- Sau khi chuyển sang PWA hostname, chỉ đổi IP không phải cài lại ứng dụng/CA/quyền thông báo. Phiên hết hạn hoặc bị thu hồi vẫn cần ghép lại. Mạng chặn mDNS hoặc chặn các thiết bị liên lạc vẫn có thể không dùng được; ưu tiên hotspot riêng khi demo.
- PWA IP cũ chưa chuyển vẫn bị phụ thuộc IP như trước. Không dùng IP dự phòng để thay origin chính một cách tự động.
- Laptop khác: clone, setup local, dùng cùng email nếu muốn; iPhone phải tin CA của laptop đó và ghép riêng. Mỗi backend có dữ liệu/phiên/subscription riêng, Git không đồng bộ chúng.
- CA gần hết hạn: setup dừng có thông báo thay vì âm thầm đổi CA. Cần chủ động cấp CA mới và cài lại tin cậy trên điện thoại. Không xóa khóa để thử sửa lỗi kết nối.

## 7. Khi điện thoại không mở được trang

Chạy `npm run pwa:doctor` trên laptop để phân biệt lỗi interface, phân giải tên, chứng chỉ, gateway và backend. Lệnh chỉ đọc, không nạp ESP/cài CA/đổi firewall hoặc phát cảnh báo. Sau đó thử HTTPS bằng Safari trên iPhone; laptop tự phân giải thành công chưa chứng minh điện thoại truy cập được.

Kiểm tra hai máy cùng LAN, gateway còn chạy và mạng không chặn multicast/thiết bị liên lạc. Không dùng Wi-Fi captive portal của quán làm đường ESP trực tiếp. Nếu tên vừa đổi IP còn bị cache, đợi TTL mDNS 30 giây rồi thử lại.

Nếu Windows Firewall chặn, chỉ thêm quy tắc trên mạng riêng đáng tin cậy, cho Node và LAN hiện tại. Ví dụ chạy PowerShell quản trị sau khi tự kiểm tra profile đang là Private:

```powershell
Get-NetConnectionProfile
$asdNodePath = (Get-Command node).Source
New-NetFirewallRule -DisplayName 'ASD-EASE PWA LAN' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443,8444 -Profile Private -RemoteAddress LocalSubnet -Program $asdNodePath
$asdPythonPath = (Resolve-Path .\.venv\Scripts\python.exe).Path
New-NetFirewallRule -DisplayName 'ASD-EASE mDNS LAN' -Direction Inbound -Action Allow -Protocol UDP -LocalPort 5353 -Profile Private -RemoteAddress LocalSubnet -Program $asdPythonPath
```

Không tắt firewall toàn máy. Lệnh setup không tự cài CA, đổi profile mạng hay thêm quy tắc quản trị.

Nếu hết demo và không còn dùng laptop này, ngắt ghép nối trên PWA, xóa ứng dụng/cấu hình CA tương ứng trên iPhone và tự gỡ quy tắc `ASD-EASE PWA LAN`/`ASD-EASE mDNS LAN` nếu đã thêm.

## 8. Các giới hạn đã chủ động giữ

Giao diện điện thoại gồm Theo dõi, Báo cáo và Cài đặt. Xem [bố cục, chức năng và kiểm thử mobile](PWA-MOBILE-UI.md).

- Chỉ cảnh báo **LIVE_AI** mới lưu được đưa vào hàng chờ Web Push; không có nút gửi cảnh báo thử, không gửi cảnh báo TEST.
- Giữ nguyên ngưỡng/hysteresis và xác nhận 10 giây của backend; PWA không tự tính lại mức cảnh báo từ xác suất.
- Không đưa số đo HR/GSR hoặc thông tin người đeo vào payload push.
- Backend local chạy một tiến trình quản lý hàng chờ; không chạy nhiều Uvicorn worker độc lập trên cùng DB cho cấu hình demo này.
- Không gửi lại lịch sử khi vừa đăng ký điện thoại. Cảnh báo đã ACK, đã dịu, phiên bị thu hồi hoặc job quá 60 giây được bỏ trước khi gửi. Push đã vào dịch vụ nhà cung cấp có thể đến trễ; khi đó hiện thông báo lịch sử và yêu cầu mở ứng dụng kiểm tra.
- Timeout không xác định được kết quả được lưu `UNKNOWN`, tránh tự gửi lại gây trùng. Chỉ lỗi rõ 429/5xx được thử tối đa 3 lần.
- Dữ liệu offline chỉ gồm tài nguyên tĩnh/trang báo mất mạng, không cache API/PIN/cookie/đồ thị live.

Kết quả kiểm thử và bài còn cần iPhone thật: [PWA-VERIFICATION.md](PWA-VERIFICATION.md).

## Quản lý điện thoại đã ghép

Trên laptop, mở **Điện thoại → Đã ghép** để xem các điện thoại có quyền theo dõi ESP đang chọn. Có thể đổi tên và thu hồi riêng từng phiên; thêm điện thoại khác bằng QR/PIN mới không làm mất quyền của máy trước.

- Tên mặc định như `iPhone · Safari` được lưu cố định từ lúc ghép. Trạng thái, lần cập nhật hoặc thay đổi thông tin trình duyệt không đổi tên; người dùng có thể tự đổi tên. Phiên cũ giữ tên đang hiển thị khi bổ sung thông tin hoạt động.
- Mỗi điện thoại có một dòng dưới tên: `Đang hoạt động` màu xanh lá khi phiên còn hạn và trang đã gửi cập nhật trong 60 giây gần nhất; còn lại hiện `Hoạt động gần nhất: HH:mm:ss · dd/MM/yyyy` màu xám, hoặc `Chưa ghi nhận hoạt động` nếu chưa có dữ liệu. Không thêm nhãn ở góc phải. Trang đang mở ở phía trước gửi cập nhật mỗi 30 giây; danh sách kiểm tra lại mỗi 10 giây. Đây không phải trạng thái đăng ký Web Push: khóa màn hình có thể ngừng cập nhật hoạt động dù vẫn nhận thông báo nền.
- Mở lại bản mới trên điện thoại để bổ sung hoạt động cho phiên cũ; không cần ghép lại phiên còn hạn.
- Phiên đã thu hồi biến mất khỏi danh sách, kể cả khi tải lại. Backend giữ dấu thu hồi nội bộ để chặn truy cập, không xóa dữ liệu đo hoặc lịch sử cảnh báo. Safari và PWA có thể tạo hai phiên trên cùng một máy; thu hồi chỉ tác động phiên đã chọn.
- Điện thoại bị thu hồi vẫn có thể ghép lại bằng QR/PIN mới. Lần ghép lại cấp phiên mới; token cũ vẫn bị chặn, không khôi phục phiên đã thu hồi. Cấp lại quyền thông báo trong ứng dụng nếu đăng ký cũ không còn hợp lệ.

API quản lý dùng quyền người vận hành: `GET /api/v1/auth/teacher/sessions?device_id=…`, `PATCH /api/v1/auth/teacher/sessions/{session_id}` với `display_name`, và `DELETE` cùng đường dẫn. Điện thoại chỉ gửi `POST /api/v1/auth/teacher/heartbeat` bằng cookie của chính nó; không có quyền liệt kê, đổi tên hoặc thu hồi phiên máy khác. Dữ liệu lưu thêm trong bản ghi vận hành hiện có, không cần migration DB.
