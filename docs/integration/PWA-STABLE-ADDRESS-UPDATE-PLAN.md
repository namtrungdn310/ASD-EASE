# Kế hoạch: địa chỉ PWA cố định và cập nhật giao diện điện thoại

Ngày lập: 03/12/2026. **Đã triển khai phần mềm trên nhánh `feature/pwa-stable-lan-updates`**. Kết quả thực tế và giới hạn xem [nhật ký](PWA-IMPLEMENTATION-LOG.md) và [kiểm thử](PWA-VERIFICATION.md). Các checkbox bên dưới là checklist gốc, không tự đánh tất cả PASS khi chưa thử đổi mạng/nhận push trên điện thoại thật.

Điểm xuất phát: nhánh `fix/post-calibration-dataset-capture`, HEAD `2047a4b`, kèm nhiều thay đổi chưa commit trong workspace. SHA này chỉ xác định lịch sử Git; bản đang chạy còn có các thay đổi local. Khi triển khai phải đọc lại trạng thái thực tế, không khôi phục workspace về SHA này.

## 1. Kết quả cần đạt

Sau một lần chuyển sang địa chỉ mới, cùng một iPhone dùng một biểu tượng ASD-EASE để truy cập cùng laptop qua các mạng LAN được hỗ trợ. Đổi IP không buộc cài lại PWA hoặc cấp lại quyền thông báo chỉ vì địa chỉ thay đổi.

Khi sửa frontend, laptop tiếp tục dùng Vite như hiện tại. Bản điện thoại được build lại tự động và chỉ đưa vào phục vụ sau khi build thành công. Điện thoại đang mở thấy nút **Cập nhật**, tự chọn thời điểm tải giao diện mới; không tự làm gián đoạn việc theo dõi hay xác nhận cảnh báo.

Luồng dùng hằng ngày:

```text
Laptop, ESP và điện thoại vào mạng LAN phù hợp
→ bật Docker Desktop và cấp nguồn ESP
→ npm run dev
→ Dashboard laptop: chọn thiết bị, bấm Kết nối
→ iPhone: mở ứng dụng đã cài bằng địa chỉ tên cố định
→ tiếp tục dùng phiên giáo viên và quyền thông báo còn hiệu lực
```

Không hứa tự kết nối qua mọi Wi-Fi quán. Mạng chặn liên lạc giữa thiết bị hoặc chặn multicast có thể làm luồng này không hoạt động; hotspot riêng là phương án demo chủ động.

## 2. Phạm vi và các logic phải giữ

Triển khai địa chỉ HTTPS ổn định, công bố tên trong LAN, build/cập nhật PWA và chẩn đoán setup. Giữ nguyên giao diện đã chốt, chỉ thêm trạng thái cập nhật nhỏ khi cần.

Các ràng buộc:

- Giữ luồng cảm biến → ESP → MQTT → backend → Dashboard; trang điện thoại dùng API và cơ chế cập nhật hiện có.
- Không sửa HR, Kalman, model, 32 feature, thuật toán chất lượng tín hiệu hoặc tốc độ lấy mẫu.
- Không thay cửa sổ AI 60 giây/cập nhật 10 giây, hiệu chuẩn, mất tiếp xúc 5 giây hoặc nhịp duy trì 12 giây.
- Không thay ngưỡng 80/90%, hysteresis 65/85% hoặc yêu cầu mức cao liên tục 10 giây mới báo điện thoại.
- Không sửa logic kết nối/ngắt kết nối, mở lượt mới, gán nhãn, số đợt hay đối tượng thu dữ liệu.
- `npm run dev` không tự nạp firmware. `npm run device:flash` vẫn là thao tác nạp riêng.
- Không thêm Telegram, cảnh báo thử trên giao diện, cloud tunnel, tên miền công cộng hay yêu cầu mua dịch vụ.
- Không tự cài CA, đổi cấu hình Windows Firewall hoặc đổi quyền mạng của hệ điều hành.
- Không kéo dài phiên giáo viên hay tự cấp quyền thông báo để che lỗi kết nối.

**Tách rõ điện thoại và ESP:** tên cố định ở kế hoạch này giải quyết địa chỉ web/PWA. ESP hiện vẫn dùng cấu hình Wi-Fi và IP broker trong header. Nếu đổi các giá trị đó thì vẫn cần nạp lại ESP; không tự thay broker firmware sang `.local` trong cùng đợt.

## 3. Những gì đã xác minh

| Thành phần | Hiện tại | Việc cần làm |
|---|---|---|
| `scripts/setup_pwa.py` | Chỉ nhận IPv4 LAN, origin theo IP; SAN gồm IP/loopback/localhost; tái sử dụng CA và VAPID | Tách hostname ổn định khỏi địa chỉ bind; thêm DNS SAN và migration cấu hình |
| `scripts/local_dev.py` | Giữ origin HTTPS chỉ khi hostname nằm trong danh sách IP hiện tại | Nhận biết origin `.local` do setup quản lý; không làm mất CORS sau khởi động lại |
| `scripts/pwa-gateway.mjs` | Bind IP được chọn; chỉ chấp nhận Host là IP/localhost/loopback; phục vụ `frontend/dist` | Chấp nhận đúng hostname mới; phục vụ các bản build hoàn chỉnh và metadata phiên bản |
| `scripts/dev.mjs` | Build PWA một lần lúc chạy, sau đó chạy Vite laptop | Quản lý thêm mDNS và tiến trình build theo dõi thay đổi; cleanup đầy đủ |
| `frontend/src/utils/pwa.ts` | Đăng ký service worker, chờ ready, chưa quản lý cập nhật giao diện | Theo dõi phiên bản, worker chờ, thao tác cập nhật và lỗi/retry |
| `frontend/public/sw.js` | Cache static giới hạn; không cache API/PIN; nhận push và mở trang giáo viên | Version cache/worker đồng bộ với bản build; cập nhật do người dùng xác nhận |
| `frontend/public/manifest.webmanifest` | `id`, `start_url`, scope dùng đường dẫn tương đối với origin | Giữ manifest ID và đường dẫn; origin đổi lần đầu vẫn là ứng dụng khác |
| `TeacherPhoneModal.tsx`, `api/alerts.ts` | URL ghép nối lấy từ `public_origin`; parser yêu cầu cùng origin | Đồng bộ origin mới, giữ kiểm tra quyền và mã một lần |
| Backend teacher/push | Origin allowlist, cookie HttpOnly, quyền theo thiết bị, phiên có hạn | Hồi quy bảo đảm đổi địa chỉ/build không làm mất hoặc nới quyền |

Người dùng đã xác nhận trên iPhone: cài CA, bật tin cậy, mở HTTPS, thêm PWA, vào giao diện giáo viên và thực hiện bước bật thông báo. **Chưa có bằng chứng một cảnh báo thật đã đến màn hình khóa.** Không lấy kết quả đăng ký thông báo làm nghiệm thu giao nhận.

Các tài liệu PWA cũ còn ghi “chờ email/setup iPhone”. Khi bàn giao triển khai phải cập nhật theo các mốc đã xác nhận, không giữ mô tả tiến độ lỗi thời.

## 4. Kiến trúc đích

### 4.1. Tên truy cập riêng cho từng laptop

Tên tự sinh dạng `asd-ease-<mã-máy>.local`, ví dụ minh họa `asd-ease-a1b2c3d4.local`. Mã máy được tạo một lần, lưu local, không phụ thuộc đường dẫn repo hoặc tên Wi-Fi. Có thể chọn tên dễ nhớ khi setup lần đầu, nhưng không đổi ngầm sau khi đã cài PWA.

```text
Ứng dụng iPhone
  https://asd-ease-<mã-máy>.local:8443/#teacher
                ↓ mDNS tìm địa chỉ LAN hiện tại
        HTTPS gateway trên Windows
                ↓ proxy cùng origin
        Backend/cookie/teacher API/push
```

Bonjour dùng `.local` cho phân giải multicast trong cùng local link; đây không phải tên miền Internet hoặc bản ghi DNS tự có sau khi đặt tên. Cần chương trình trên laptop thực sự trả lời tên đó. [Apple: Domain Naming Conventions](https://developer.apple.com/library/archive/documentation/Cocoa/Conceptual/NetServices/Articles/domainnames.html)

### 4.2. Dữ liệu cấu hình phải tách biệt

Nâng cấu hình `infra/pwa/local/settings.json` có phiên bản schema, gồm:

| Trường dự kiến | Ý nghĩa |
|---|---|
| `settingsVersion` | Phiên bản cấu hình và quy tắc migration |
| `machineId` | Danh tính local ổn định của laptop/bộ setup |
| `hostname` | Tên `.local` đã chọn; là phần ổn định của origin |
| `bindAddress` | IPv4 LAN hiện tại mà điện thoại có thể truy cập |
| `httpsPort` | Giữ 8443 mặc định, không tự đổi khi cổng bận |
| `certificatePort` | Cổng tải CA public khi onboarding |
| `origin` | Giá trị suy ra từ hostname + cổng, không cho các file tự ghép khác nhau |
| Các trường cũ còn cần | Email liên hệ, fingerprint CA, cổng backend |

Chỉ lưu thông tin cấu hình cần thiết. Khóa CA, server và VAPID vẫn ở các file local đã bị Git bỏ qua. Không đưa mật khẩu, PIN, token hoặc khóa vào mDNS TXT, metadata phiên bản, frontend bundle hay log.

### 4.3. Phân giải tên nằm trên Windows, không trong Docker

Ưu tiên đánh giá `python-zeroconf` chạy trong `.venv` của laptop. Launcher Node quản lý tiến trình này. Không thêm mDNS vào container backend và không buộc cài Bonjour toàn hệ thống nếu thư viện đáp ứng được.

- Công bố hostname A record và dịch vụ HTTPS trên interface đã chọn.
- Chỉ công bố IPv4 thực sự truy cập được; không quảng bá IP WSL/Docker/VPN chỉ vì nó tồn tại.
- Không công bố AAAA nếu gateway chưa phục vụ IPv6 tương ứng.
- Đợi gateway sẵn sàng rồi mới quảng bá dịch vụ.
- Dừng có gửi thông báo rút dịch vụ và đóng socket; lần chạy sau không còn responder của tiến trình cũ.
- Kiểm tra xung đột cả **hostname/A record** và **service instance**. Không mặc định thư viện kiểm tra instance đồng nghĩa đã bảo vệ hostname.
- Khi tên đã dùng bị xung đột, báo lỗi rõ; không tự đổi hậu tố khiến origin của PWA đã cài thay đổi.

Thư viện có API chọn interface, đăng ký và hủy dịch vụ; cần thử đúng bản được pin trước khi tích hợp. [Tài liệu python-zeroconf](https://python-zeroconf.readthedocs.io/en/stable/api.html)

### 4.4. Chính sách đổi mạng

Mốc triển khai chính hỗ trợ **đổi mạng rồi chạy lại `npm run dev`**. Tên PWA giữ nguyên, IP công bố và địa chỉ bind cập nhật theo LAN mới.

Không mặc định hỗ trợ chuyển mạng hoàn toàn liền mạch khi launcher vẫn đang chạy: broker Compose và ESP có cấu hình riêng. Nếu mạng đổi giữa buổi, hiển thị mất kết nối đúng thực tế; chạy lại launcher để đồng bộ, nạp ESP nếu header mạng thay đổi. Việc tự chuyển tất cả listener/container trong lúc đo là phạm vi sau.

Phát hiện interface theo thứ tự: địa chỉ được người dùng chọn còn hợp lệ → LAN đã lưu còn hợp lệ → một ứng viên rõ ràng. Có nhiều mạng thì cần chọn có chủ đích; không tự chọn adapter có default gateway khi ESP/iPhone đang ở Windows Mobile hotspot khác.

## 5. Thứ tự triển khai và điều kiện qua từng phần

### Phần 0 — Ghi nhận hiện trạng và tách thay đổi

- [ ] Kiểm tra status, nhánh và các sửa đổi local; không reset, clean, stash hàng loạt hoặc tự pull đè workspace.
- [ ] Ghi danh sách file hiện có thuộc PWA, phân biệt phần mới với các task HR/AI/gán nhãn/báo cáo.
- [ ] Ghi baseline: thời gian khởi động, thời gian build PWA, nhịp cập nhật điện thoại, trạng thái ghép nối và push.
- [ ] Bảo toàn CA/VAPID/cookie secret/DB; thử migration trong thư mục tạm trước, không dùng khóa thật làm fixture.
- [ ] Chọn nhánh triển khai `feature/pwa-stable-lan-updates` khi có thể tách thay đổi an toàn. Nếu workspace chưa phù hợp, chuẩn bị diff/commit theo phạm vi trước; không giả định dev đã chứa PWA hiện tại.

Đầu ra: bản ghi baseline và phạm vi diff, chưa đổi địa chỉ iPhone.

### Phần 1 — Kiểm chứng mDNS trên máy và iPhone thật

- [ ] Chọn phiên bản thư viện tương thích Python đang dùng, pin dependency local; đề xuất `scripts/requirements-local.txt`, không nhét dependency chỉ dùng ở Windows vào image backend.
- [ ] Tạo module mDNS nhỏ có thể start/stop độc lập, trả trạng thái ready/failure rõ.
- [ ] Thử tên tạm để xác nhận iPhone phân giải được trên LAN đang dùng, sau đó Windows Mobile hotspot và hotspot iPhone theo điều kiện có sẵn.
- [ ] Thử Windows có responder mDNS khác/UDP 5353 đang dùng; không kill dịch vụ hệ thống hoặc tuyên bố cổng dùng chung là luôn lỗi.
- [ ] Kiểm tra host conflict bằng test có kiểm soát, không quảng bá một tên đã dùng rồi tự gán IP khác.
- [ ] Khi lỗi: phân biệt tên chưa phân giải, TCP không tới, TLS không hợp lệ, backend chưa sẵn sàng.

Đầu ra: bằng chứng phân giải trên iPhone và phương án adapter. **Chưa chuyển origin chính nếu chưa đạt phần này.** Nếu mạng chặn mDNS, giữ luồng IP hiện tại và hướng dẫn dùng hotspot riêng; không gọi đó là tự động thành công.

### Phần 2 — Cấu hình ổn định, TLS, Host, CORS và QR

- [ ] Migration settings v1 → v2 có thể chạy lại, giữ machineId/hostname/CA/VAPID. Cấu hình thiếu hoặc hỏng phải báo lỗi, không sinh lại danh tính để lách lỗi.
- [ ] Validate hostname ASCII, DNS label hợp lệ, độ dài và hậu tố `.local`; không nhận URL, path, port hay wildcard trong trường hostname.
- [ ] Tách `hostname` khỏi `bindAddress` ở setup và gateway; tên ổn định không bị ghi đè bởi IP broker.
- [ ] Chứng chỉ server có DNS SAN cho hostname ổn định, loopback và IP dự phòng phù hợp. Giữ CA cũ để iPhone đã tin không phải cài CA lại.
- [ ] Tái sử dụng leaf còn hợp lệ; chỉ cấp lại khi SAN đổi hoặc gần hết hạn. Cấp lại file theo cách an toàn, tránh cặp cert/key dở.
- [ ] Đồng bộ chính xác `PWA_PUBLIC_ORIGIN`, CORS backend, URL/QR/PIN và Host allowlist HTTP/HTTPS/WS.
- [ ] Sửa `local_dev.prepare()` để không loại origin `.local` do setup quản lý sau mỗi lần chạy.
- [ ] Các API điện thoại giữ cùng origin HTTPS; không bị nhúng URL `localhost:8002` hoặc `ws://` vào luồng điện thoại.
- [ ] `/__local/session` vẫn chỉ hoạt động trên localhost laptop; không proxy bridge cấp quyền người vận hành ra PWA.
- [ ] Host lạ, Origin lạ, đường dẫn khóa/cấu hình vẫn bị chặn; không dùng allowlist `*`.
- [ ] Nếu dùng IP để chẩn đoán, ghi rõ đó là địa chỉ dự phòng, không tự thay QR chính sang IP hoặc di chuyển phiên đăng nhập.

Đầu ra: iPhone mở HTTPS bằng tên cố định, đăng nhập đúng quyền thiết bị; restart launcher không làm mất cấu hình origin.

### Phần 3 — Tích hợp launcher và kiểm tra setup

- [ ] `npm run dev`: chuẩn bị cấu hình → backend/broker healthy → có bản PWA hợp lệ → gateway ready → mDNS ready → Vite laptop.
- [ ] Nhận biết cấu hình PWA chưa bật; người chỉ dùng laptop không bị buộc setup CA/mDNS.
- [ ] Lỗi mDNS/PWA được mô tả riêng, không làm dừng Dashboard nếu backend/broker vẫn có thể chạy bình thường. Không in “PWA sẵn sàng” khi chỉ một thành phần đã lên.
- [ ] Ctrl+C/SIGTERM và lỗi giữa chừng phải dọn watcher, responder, gateway, timer; không mở cửa sổ console phụ. Giữ chính sách Docker stop hiện tại, không tự xóa container/volume.
- [ ] Thêm `npm run pwa:doctor`: kiểm tra cấu hình, interface, phân giải tên, chứng chỉ, cổng/gateway và backend; không sửa header, rotate khóa, cài CA, sửa firewall hoặc phát cảnh báo.
- [ ] Kết quả doctor che secret; tách “kiểm tra từ laptop” và “iPhone đã truy cập”, vì tự phân giải trên laptop không chứng minh điện thoại vào được.
- [ ] Nếu cần firewall: tài liệu nêu TCP 8443/8444 và UDP 5353, giới hạn mạng/interface cần dùng. Không tự đổi Wi-Fi quán thành mạng tin cậy hoặc tắt firewall toàn máy.

Đầu ra: một lệnh chạy và một lệnh kiểm tra, thông báo đủ ngắn để người dùng biết bước xử lý tiếp theo.

### Phần 4 — Tự build giao diện điện thoại và xuất bản an toàn

- [ ] Giữ HMR của Dashboard localhost; điện thoại tiếp tục nhận bundle đã build, không mở Vite source/dev bridge ra mạng làm cách tắt.
- [ ] Dùng cơ chế theo dõi thay đổi tương thích Vite 8.3.6/Node 22. Có một hàng chờ build, debounce đề xuất 500 ms; đang build thì gom thay đổi vào lượt tiếp theo, không chạy nhiều build chồng nhau.
- [ ] Theo dõi `src`, `public`, `index.html` và đầu vào build cần thiết. Thay Vite config/dependency/environment phải yêu cầu restart hoặc tái khởi tạo có kiểm soát, không giả vờ watcher tự nhận mọi cấu hình.
- [ ] TypeScript và Vite build phải thành công trước khi xuất bản. Public asset/icon/manifest/SW được đưa vào cùng một bản; lỗi type hoặc cú pháp giữ bản tốt trước đó.
- [ ] Build vào staging riêng, không xóa hoặc ghi đè thư mục gateway đang phục vụ. Kiểm tra đủ index, chunk, manifest, icon, offline và worker rồi mới đổi con trỏ bản đang phục vụ.
- [ ] Dùng đường dẫn tài nguyên có version/content hash hoặc kho asset bất biến để client bản cũ vẫn tải được lazy chunk. Không chỉ đổi index rồi xóa chunk cũ.
- [ ] Giới hạn dung lượng và thời gian giữ bản cũ; đề xuất giữ bản hiện tại + hai bản trước, cùng thời gian lưu asset 24 giờ. Client cũ hơn mức đó được nhắc cập nhật nếu chunk không còn, không lặp reload vô hạn.
- [ ] Tái sử dụng build nếu fingerprint đầu vào không đổi giữa các lần chạy; không lấy mtime hay ngày build làm lý do luôn phát sinh phiên bản mới.
- [ ] Thay frontend không recreate backend/container, không reset phiên đo hoặc tạo lại credential. Thay backend vẫn theo cơ chế build hiện có.
- [ ] Nếu build lỗi lúc khởi động mà có bản tốt: dùng bản tốt, báo rõ chưa có thay đổi mới. Nếu chưa có bản nào: PWA báo chưa sẵn sàng, Dashboard vẫn theo điều kiện chạy riêng.

Vite có build watch, nhưng thay cấu hình có thể cần khởi động lại; phần xuất bản nguyên vẹn phải do launcher/bộ quản lý build bảo đảm. [Tài liệu Vite](https://vite.dev/guide/build.html)

Đầu ra: lưu file frontend → build thành công → phiên bản mới sẵn sàng, không có khoảng trống index/chunk trong khi build.

### Phần 5 — Cập nhật PWA có kiểm soát

- [ ] Gateway cung cấp metadata cùng origin tại `/version.json`, `Cache-Control: no-store`: protocol version, build ID và thời điểm bản được xuất bản. Không có secret/địa chỉ endpoint push/ID phiên đo.
- [ ] UI đọc khi mở ứng dụng, khi trở lại foreground và mỗi 30 giây khi đang hiển thị; không poll nền hoặc timer vô hạn để giả lập hoạt động khi iOS khóa màn hình.
- [ ] Service worker loại metadata phiên bản khỏi cache; cache static có version và giới hạn. API, PIN, số đo, cảnh báo và thao tác xác nhận không cache.
- [ ] Gắn worker với build ID để phát hiện cả thay React/CSS khi source worker không đổi. Giữ nguyên scope/manifest ID và chức năng push.
- [ ] Khi có bản mới, hiển thị một dòng **Có bản cập nhật — Cập nhật** trong vùng thiết lập hiện có của điện thoại. Không mở modal tự động, không che cảnh báo, không thêm mục sidebar mới trên laptop.
- [ ] Chỉ người dùng bấm mới kích hoạt worker chờ bằng message kiểm tra hợp lệ, rồi tải lại một lần. Có xử lý trường hợp không có worker chờ, worker đang cài hoặc vừa có bản mới hơn.
- [ ] Chưa có build mới thì không hiện nút; đang cập nhật có trạng thái; lỗi có Thử lại. Không auto `skipWaiting` ở install rồi tự reload mọi client.
- [ ] Khi đang có cảnh báo chưa xác nhận hoặc request ACK/snooze/logout đang gửi, giữ chức năng cảnh báo ưu tiên; trì hoãn cập nhật đến khi thao tác ổn định và giải thích ngắn. Không tự xác nhận cảnh báo để mở khóa cập nhật.
- [ ] Sau cập nhật, tải lại quyền, trạng thái cảnh báo và dữ liệu mới từ backend. Không gọi Start/reset đo/hiệu chuẩn chỉ vì reload điện thoại.
- [ ] Cookie, local keys và subscription giữ nguyên nếu còn hợp lệ; không tự unsubscribe/re-pair vì build ID đổi. Quyền hết hạn vẫn phải đăng nhập lại.
- [ ] AudioContext không được giả định còn quyền phát sau reload. Nút bật chuông trong trang phản ánh đúng thực tế và có thể cần chạm lại; Web Push là quyền riêng.
- [ ] CSS và thao tác theo React/UI hiện tại, chạm tối thiểu 44 px trên điện thoại, thông báo `role=status`, không đổi focus; không làm nhảy nội dung cảnh báo.

Vòng đời service worker có giai đoạn worker mới chờ để tránh trộn phiên bản; cập nhật phải phối hợp với trang đang mở. [Service worker lifecycle](https://web.dev/articles/service-worker-lifecycle)

Đầu ra: bấm Cập nhật lấy đúng bản mới, không mất quyền hoặc nhân đôi cảnh báo, không làm thao tác ACK chạy lại.

### Phần 6 — Chuyển iPhone hiện tại sang tên cố định

- [ ] Chỉ bắt đầu khi phần 1–3 đạt; hiện tại PWA theo IP vẫn dùng được, không xóa trước để “chuẩn bị”.
- [ ] Chạy setup nâng cấu hình trên laptop, giữ nguyên CA/VAPID; kiểm fingerprint CA không đổi.
- [ ] Trên Safari iPhone mở HTTPS hostname mới, xác nhận không lỗi chứng chỉ.
- [ ] Thêm PWA cho địa chỉ mới; tạo mã ghép nối mới trên laptop, ghép trong PWA mới và tự bấm Bật thông báo.
- [ ] Origin IP và origin `.local` là hai vùng lưu trữ/quyền khác nhau. Không thể bảo đảm chuyển cookie, quyền notification hay subscription tự động; người dùng phải làm bước ghép/cấp quyền một lần khi chuyển.
- [ ] Xử lý đăng ký push cũ của chính ứng dụng cũ để tránh nhận trùng sau migration. Không xóa toàn bộ phiên/subscription của giáo viên khác; nếu chưa thể thu hồi chọn lọc, ghi rõ cách ngắt ghép nối ứng dụng cũ.
- [ ] Sau khi bản mới được xác nhận hoạt động mới gỡ biểu tượng PWA IP cũ. Không gỡ CA đã tin.
- [ ] Thử ngắt/chạy lại launcher và một lần đổi LAN/IP, mở lại đúng biểu tượng mới; không yêu cầu cài lại chỉ vì đổi IP.

Đầu ra: người dùng xác nhận dùng được qua tên ổn định; ghi riêng kết quả foreground, quyền push và nhận thông báo khóa màn hình.

### Phần 7 — Tài liệu, dọn luồng cũ và bàn giao

- [ ] Cập nhật `PWA-SETUP.md`, `PWA-WEB-PUSH.md`, `05-ONE-COMMAND-DEV.md` về địa chỉ chính, cập nhật UI, đổi mạng và nạp ESP riêng.
- [ ] Cập nhật `PWA-VERIFICATION.md` với lệnh, commit/diff và PASS/FAIL/NOT_RUN thật; không thay lịch sử kiểm thử bằng tuyên bố chung.
- [ ] Bỏ đường khởi động build-once cũ sau khi watcher đạt; không để hai gateway, hai responder hoặc hai bộ build cùng chạy.
- [ ] Giữ fallback IP có chủ đích cho chẩn đoán và rollback; bỏ đoạn ghép URL/CORS trùng lặp sau khi hợp nhất nguồn cấu hình.
- [ ] Runtime/staging/build output phải được Git bỏ qua; dọn chỉ các thư mục sinh ra do PWA, có giới hạn và kiểm tra đường dẫn trong workspace trước khi xóa.
- [ ] Không xóa dataset, raw, nhãn, báo cáo, CA/VAPID hoặc các file nghiên cứu HR chỉ vì không liên quan task này.
- [ ] Chạy kiểm tra tổng hợp một lần ở cuối; commit theo phần, chưa push/merge nếu người dùng chưa yêu cầu cho đợt này.

## 6. File dự kiến sửa/tạo

Tên file mới dưới đây là dự kiến; khi triển khai ưu tiên module ít và trách nhiệm rõ, không tạo thêm tầng chỉ để đủ danh sách.

| File/nhóm file | Trách nhiệm |
|---|---|
| `scripts/setup_pwa.py`, `pwa-setup.mjs` | Settings v2, hostname, cert DNS SAN, migration và CLI |
| `scripts/local_dev.py` | Chọn LAN, giữ origin ổn định trong cấu hình backend |
| Mới `scripts/pwa_mdns.py` | Công bố/rút tên, ready/failure, interface và conflict |
| Mới `scripts/requirements-local.txt` | Dependency host được pin, hướng dẫn cài vào `.venv` |
| `scripts/pwa-gateway.mjs` | Host allowlist, bản build được xuất bản, version metadata, proxy an toàn |
| Mới `scripts/pwa-build.mjs` | Build queue, staging, publish, giữ bản cũ và cleanup |
| Mới `scripts/pwa-doctor.mjs` | Chẩn đoán không làm thay đổi cấu hình |
| `scripts/dev.mjs`, root `package.json` | Lifecycle các tiến trình và lệnh doctor |
| `frontend/vite.config.ts`, scripts build/icon nếu cần | Build staging, version, theo dõi public assets |
| `frontend/public/sw.js`, `src/utils/pwa.ts` | Worker/update/cache lifecycle |
| Mới `frontend/src/components/PwaUpdateNotice.tsx` | Nút cập nhật nhỏ, không che cảnh báo |
| `TeacherMobile.tsx`, `TeacherPhoneModal.tsx`, `api/alerts.ts`, CSS | Nối cập nhật và URL đúng origin vào UI hiện tại |
| Test gateway/setup/local-dev/worker/pairing/push và test build/mDNS/update mới | Kiểm tra liên kết giữa các phần, không chỉ tìm chuỗi trong source |
| `.gitignore`, docs PWA | Bỏ qua output local; hướng dẫn và bằng chứng |

Backend không cần API mới cho build metadata: gateway phục vụ `/version.json`. Chỉ sửa code backend nếu kiểm tra phát hiện một kiểm tra hostname/origin hiện có chưa hỗ trợ và thực sự cần; giữ nguyên quyền teacher/operator.

## 7. Ma trận kiểm thử

Tất cả các ca hiện ở trạng thái **TODO**, trừ các xác nhận người dùng được ghi ở phần 3. Test tự động dùng khóa/cấu hình tạm; không gửi push tới điện thoại người dùng để thay cho bước nghiệm thu đã thống nhất.

| ID | Ca cần thử | Kết quả yêu cầu |
|---|---|---|
| N01 | Setup v1 → v2, chạy lại, đổi IP | CA/VAPID/hostname giữ nguyên; DNS SAN và origin đúng |
| N02 | Thiếu khóa, settings hỏng, CA hết/gần hết hạn | Báo rõ, không tự sinh CA mới hoặc xóa cấu hình |
| N03 | Tên không hợp lệ, tên/service trùng | Từ chối hoặc báo conflict; không đổi tên âm thầm |
| N04 | Nhiều interface, VPN/WSL, hotspot không default gateway | Không công bố IP sai; cho chọn interface khi cần |
| N05 | Công bố, phân giải và rút tên | Query thật lấy đúng A record; không trả IP đã rút |
| N06 | iPhone trên LAN/router, Windows hotspot, iPhone hotspot | Ghi riêng kết quả từng mạng; chưa thử là NOT_RUN |
| N07 | Hai laptop trong cùng LAN | Tên/CA/VAPID riêng, không ghép nhầm; clone không sao chép khóa |
| N08 | Restart launcher, cổng bận, tiến trình con chết | Không nhân đôi responder/watcher, log phân biệt đúng lỗi |
| N09 | Host/Origin lạ, đường dẫn key/env, bridge local | Chặn đúng; PWA không lấy quyền operator |
| N10 | QR/PIN `.local`, cookie HTTPS, API/WS | Ghép đúng thiết bị, không vòng qua localhost điện thoại |
| B01 | Sửa CSS/React/public asset/icon/manifest/SW | Chỉ build thành công mới đổi bản; không thiếu asset |
| B02 | Type lỗi/build lỗi, sửa dồn và build chồng | Giữ bản tốt; hàng chờ gộp; không publish bản dở |
| B03 | Client cũ tải lazy chunk trong/sau build mới | Chunk còn trong thời gian giữ; quá hạn có xử lý cập nhật |
| B04 | Restart không đổi source | Dùng lại bản hợp lệ, không báo cập nhật giả |
| U01 | Phát hiện phiên bản khi mở/foreground/poll | Không cache metadata, không poll khi hidden |
| U02 | Có bản mới, bấm/lùi cập nhật, controller change | Một thông báo, một reload chủ động, không vòng lặp |
| U03 | Đang ACK/snooze/cảnh báo chưa xử lý | Không mất thao tác, không tự reload hay nhân đôi ACK |
| U04 | Offline, quay lại mạng, worker install thất bại | Bản cũ còn dùng theo giới hạn; báo lỗi và retry đúng |
| U05 | Sau update hoặc đổi IP nhưng cùng hostname | Giữ phiên/subscription còn hạn, không tự hỏi quyền lại |
| U06 | Quyền bị từ chối, phiên hết hạn, thu hồi | Không báo đã bật/đã ghép thành công giả |
| P01 | Foreground có cảnh báo AI thật đủ điều kiện | Laptop/điện thoại cùng alert ID, xác nhận đồng bộ |
| P02 | Khóa iPhone, cảnh báo AI thật đủ điều kiện | Xác nhận thông báo thật tới máy; provider SENT chưa đủ |
| P03 | Mở thông báo sau update/khôi phục mạng | Đúng thiết bị, nạp trạng thái hiện tại, không trình bày cảnh báo cũ là mới |
| R01 | Hồi quy AI/thu dữ liệu/nhãn/kết nối/đếm ngược | Logic đã chốt không thay đổi |
| R02 | Giữ điện thoại/laptop theo dõi lúc build liên tiếp | Đo tuổi telemetry/độ trễ API/CPU; không phát sinh reset cửa sổ hoặc mất mẫu do cơ chế mới |

Chạy test phù hợp sau mỗi phần có thay đổi; vòng tổng hợp backend/frontend/scripts/build/Compose thực hiện ở cuối đợt, không gọi CI GitHub sau mỗi chỉnh giao diện nhỏ. Ghi baseline và số đo sau cùng; không hứa giảm độ trễ bằng con số chưa đo.

## 8. Nhánh, commit và cách khôi phục

Một nhánh triển khai `feature/pwa-stable-lan-updates`, chia commit có thể review:

1. `feat(pwa): giữ địa chỉ HTTPS cố định theo laptop`
2. `feat(dev): công bố tên LAN và kiểm tra setup PWA`
3. `feat(pwa): tự build và xuất bản giao diện điện thoại`
4. `feat(pwa): cập nhật ứng dụng theo xác nhận người dùng`
5. `test(pwa): kiểm tra đổi mạng, cập nhật và luồng cảnh báo`
6. `docs(pwa): hướng dẫn chuyển địa chỉ và dùng hằng ngày`

Trước khi tạo nhánh/commit phải tách được các thay đổi PWA đang có; không stage toàn workspace gồm task khác. Nếu cần một commit nền PWA chưa commit, ghi rõ phạm vi và xử lý trước khi xếp các commit mới.

Rollback: dừng launcher, phục hồi riêng code/config PWA theo bản sao trước migration; giữ nguyên DB/CA/VAPID. Khởi động lại origin IP cũ khi cần. PWA theo tên mới sẽ không tự trở thành PWA IP; hướng dẫn mở đúng ứng dụng dự phòng. Không reset toàn repo hoặc xóa dữ liệu để rollback tính năng mạng.

## 9. Điều kiện bàn giao

- [ ] Một hostname HTTPS giữ nguyên qua restart và ít nhất một lần đổi IP được kiểm chứng trên iPhone.
- [ ] User chỉ chuyển/cài/ghép lại một lần khi đi từ PWA IP sang PWA hostname; CA không bị thay.
- [ ] Sửa UI không đòi nạp ESP, không restart backend; chỉ hiện cập nhật khi build hợp lệ.
- [ ] Cập nhật không làm đổi phiên đo, reset 60 giây, mất ACK hoặc phát lại cảnh báo đã xác nhận.
- [ ] Phiên/quyền hết hạn và mạng không hỗ trợ được báo đúng; không quảng cáo hoạt động trên mọi mạng.
- [ ] Không còn hai luồng build/công bố tên trùng nhau; runtime có giới hạn và cleanup.
- [ ] Các bài phần mềm đạt, bằng chứng thật và phần chưa thử được ghi riêng.
- [ ] Nhận thông báo khi khóa iPhone được nghiệm thu riêng trước khi gọi đầy đủ phần Web Push.

**Bước bắt đầu khi người dùng cho triển khai:** phần 0 rồi phần 1. Kiểm chứng tên `.local` trên iPhone trước khi đổi origin hoặc yêu cầu gỡ PWA đang dùng.
