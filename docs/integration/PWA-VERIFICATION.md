# Kết quả kiểm tra PWA/Web Push

## Vòng địa chỉ cố định/cập nhật — 04/12/2026

Nhánh `feature/pwa-stable-lan-updates`, HEAD nền `2047a4b` kèm diff local, chưa commit/push. Chi tiết trong [nhật ký](PWA-IMPLEMENTATION-LOG.md). Phần kết quả 03/12 bên dưới là lịch sử, không phải trạng thái setup hiện tại.

| Bài kiểm tra mới | Kết quả |
|---|---|
| Backend toàn bộ, `python -m pytest -q` từ backend | **292 passed**, một deprecation warning Starlette/AnyIO |
| Frontend toàn bộ, `node --test --test-reporter=tap tests/*.test.mjs` | **189 passed**, không skip; log local ở `infra/pwa/local/frontend-verification.log` |
| TypeScript và Vite, `npm --prefix frontend run build` | PASS |
| Node scripts, `node --test --test-reporter=spec scripts/*.test.mjs` | **8 passed** |
| Compose và cú pháp Python/Node | PASS |
| Migration legacy → settings v2, đổi IP giữ origin/CA/VAPID, reuse leaf, missing key không rotate, validate hostname | PASS bằng thư mục tạm |
| Host conflict A/AAAA, guard bỏ qua own/goodbye nhưng bắt IP lạ | PASS unit; query mDNS độc lập thật trả đúng LAN hiện tại |
| Gateway theo hostname, metadata đổi version/no-store, chunk cũ, Host/path lạ và cookie Secure | PASS TLS server thật trên loopback |
| Build queue, lỗi build giữ bản trước, restart reuse, lock chống hai builder | PASS bằng Node/file watcher thực trong thư mục tạm |
| Cập nhật chủ động, bị chặn khi có cảnh báo, không hai lần khi bấm nhanh, worker chỉ nhận message cùng origin | PASS DOM/worker; mô phỏng browser API không thay nghiệm thu iPhone |
| File public thay đổi → publish → HTTPS đọc được → xóa probe/khôi phục nguồn | PASS trên launcher đang chạy; một lượt **2112 ms** tới publish |
| Doctor: LAN/Windows DNS/TLS/backend qua HTTPS | PASS với hostname hiện tại |
| Safari iPhone mở hostname bằng CA đã tin | USER_CONFIRMED: vào màn hình ghép nối |
| Đổi Wi-Fi/IP thật, hai laptop, iPhone hotspot/Windows hotspot | NOT_RUN trong lượt này; không suy ra từ test đổi IP bằng fixture |
| PWA hostname cài trên Màn hình chính, ghép/cấp push lại và bấm Cập nhật | Chờ thao tác/kiểm chứng người dùng |
| Push AI thật tới màn hình khóa + mở/ACK đồng bộ | NOT_RUN; đăng ký thành công hoặc provider SENT chưa phải bằng chứng giao nhận |

Không sửa thuật toán/firmware/nhãn hay nạp ESP. Một test frontend lỗi thời được sửa nhãn kỳ vọng tại 100% thành **Cần theo dõi**, theo logic đã chốt; production threshold không đổi. Các dòng log nạp firmware từ Node tests là command giả.

Ngày 03/12/2026, working tree nhánh `fix/post-calibration-dataset-capture`. Chưa commit/push. Các thay đổi trước task vẫn được giữ, không thay firmware/model hay nạp ESP trong task PWA.

## Phần đã chạy

| Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|
| Toàn bộ backend | PASS: 263 tests | `.venv/Scripts/python.exe -m pytest -q` từ `backend/` |
| Vòng cuối push/setup/auth | PASS: 35 tests | `pytest -q tests/test_web_push.py tests/test_pwa_setup.py tests/test_teacher_access.py`; gồm 2 ca URL sai bổ sung sau vòng toàn bộ |
| Toàn bộ frontend | PASS: 172 tests | `node --test --test-reporter=dot tests/*.test.mjs` từ `frontend/` |
| Node scripts | PASS: 4 tests | `node --test --test-reporter=dot scripts/*.test.mjs` |
| TypeScript và bản production PWA | PASS | `npm --prefix frontend run build` |
| Compose và cú pháp launcher | PASS | `docker compose config --quiet`, `node --check scripts/dev.mjs` |
| Khóa/chứng chỉ local bị Git bỏ qua | PASS | `git check-ignore` cho settings, VAPID và CA private; `git ls-files infra/pwa/local` không có tệp |

Backend có cảnh báo deprecation từ Starlette/AnyIO TestClient; không có test bị skip hoặc đổi ngưỡng AI để vượt test. Không gọi CI GitHub.

## Ca riêng của tính năng

- `backend/tests/test_web_push.py`: 25 ca gồm auth/CSRF/device scope, session hết hạn/thu hồi, chặn endpoint SSRF/URL sai, khóa P-256 sai, job cùng transaction với cảnh báo, chống lặp, ACK/dịu/thu hẹp quyền/hết TTL, provider 410, giới hạn retry và timeout không xác nhận. Có bài gọi **pywebpush thật** để tạo payload AES128GCM và chữ ký VAPID; HTTP bị thay bằng transport giả nên không gửi Internet.
- `backend/tests/test_pwa_setup.py`: 7 ca trên thư mục tạm; cùng email trên hai laptop giả định vẫn sinh khóa khác nhau, đổi IP giữ CA/VAPID, chứng chỉ server được CA ký đúng, không thay CA khi thiếu tệp, từ chối host không phải LAN.
- `scripts/pwa-gateway.test.mjs`: server TLS thật trên loopback/cổng tạm, client xác minh bằng CA sinh ra; proxy cookie Secure/Origin, chặn Host lạ/path khóa và chỉ public `ca.cer`. Không cài CA vào Windows hay iPhone.
- `frontend/tests/pwa-worker.test.mjs`: 4 ca chạy service worker trong VM; chỉ cache static/offline, API/PIN không cache, push tối giản/tag ổn định, payload sai bị bỏ, thông báo trễ được đánh dấu lịch sử, không chiếm trang Dashboard khi mở thông báo.
- `frontend/tests/push-notifications.test.mjs`: 3 ca React/DOM thật với PushManager giả; iPhone chưa cài PWA không hỏi quyền, hỏi quyền ngay từ thao tác chạm, đăng ký theo thiết bị, tắt đăng ký, từ chối quyền không báo thành công.
- `frontend/tests/pwa-pairing.test.mjs`: parse liên kết cùng origin và chống tiêu thụ PIN hai lần do StrictMode.
- `frontend/tests/teacher-phone-modal.test.mjs`: 5 ca ghép đúng thiết bị, hết hạn/đổi mã, retry, phản hồi cũ và focus/đóng hộp thoại. Không có form Telegram hoặc nút gửi thử.

Toàn bộ các test trên dùng dữ liệu thử được tạo trong test, không dùng hay xuất credential thật của máy.

## Chưa chạy trên thiết bị thật

| Bài nghiệm thu | Trạng thái | Cách hoàn tất |
|---|---|---|
| Setup bằng email thật trên laptop hiện tại | NOT_RUN | Đợi địa chỉ email người dùng chọn, chạy `pwa:setup`, khởi động lại `npm run dev` |
| Cài/trust CA và PWA trên iPhone | NOT_RUN | Theo bước 3–4 trong `PWA-SETUP.md` |
| QR/PIN trên Safari và phiên PWA độc lập | NOT_RUN trên máy thật | Ghép bằng mã mới trong ứng dụng đã cài; không dùng lại mã đã tiêu thụ |
| Push từ cảnh báo AI thật khi khóa màn hình | NOT_RUN | Bật quyền, giữ laptop/backend/gateway chạy, kiểm tra thông báo trên iPhone khi có cảnh báo đủ điều kiện |
| Chạm thông báo → đúng thiết bị → ACK đồng bộ laptop | NOT_RUN trên máy thật | Xác nhận từ điện thoại và quan sát cùng alert ID trên Dashboard |
| Clone laptop khác + điện thoại khác | NOT_RUN trên máy thật | Khóa và CA riêng; cùng email được phép; setup/ghép lại riêng |
| Visual QA bằng browser và màn hình nhỏ | NOT_RUN | Công cụ browser phiên này báo không có browser khả dụng. DOM tests không thay thế kiểm tra bố cục bằng mắt trên iPhone |

Không coi `SENT` là xác nhận điện thoại đã hiển thị: đây chỉ là dịch vụ push đã chấp nhận. Không coi điểm số AI hoặc dữ liệu test là cảnh báo thực nghiệm. Không tạo cảnh báo giả trên UI production để chụp kết quả.

## File chính

- Backend `services/web_push.py`: đăng ký/hàng chờ/gửi nền. `api/v1/web_push.py`: quyền đăng ký. `teacher_telemetry.py`: snapshot live được giới hạn quyền và tuổi nhận 5 giây.
- Frontend `TeacherMobile.tsx`: trang điện thoại, theo dõi và ACK. `PushNotifications.tsx`: bật/tắt push. `TeacherPhoneModal.tsx`: QR/liên kết/PIN trên laptop. `public/sw.js`: offline và tiếp nhận thông báo hệ điều hành.
- `setup_pwa.py`, `pwa-gateway.mjs`: chứng chỉ/khóa local và HTTPS; `dev.mjs` chỉ bật gateway sau khi đã có cấu hình PWA.

Hướng dẫn vận hành và giới hạn: [PWA-SETUP.md](PWA-SETUP.md).

## Giao diện mobile — 04/12/2026

- **46 frontend đạt**: hook mobile chống gói lặp/sai thiết bị/phản hồi muộn, hiệu chuẩn/ân hạn/stale, chuông và ACK, Push, cập nhật PWA, báo cáo và hồi quy biểu đồ gia tốc.
- **38 backend đạt**: báo cáo, Web Push và quyền đọc báo cáo của giáo viên. Giáo viên không được xóa hoặc đọc thiết bị ngoài phạm vi.
- TypeScript đạt; build PWA đã được gateway HTTPS phục vụ. `pwa:doctor` xác nhận LAN, DNS, chứng chỉ, gateway và backend qua HTTPS.
- Chromium với fixture riêng ở **320 / 390 / 430 / 768px**: ba mục điều hướng, bốn cảm biến, báo cáo có bản ghi, không tràn ngang, cảnh báo ở ngoài trang theo dõi, ẩn số đo quá hạn. Ảnh kiểm tra local được giữ trong thư mục ignored `infra/pwa/local/mobile-screens/`.
- Không ghi fixture vào DB thật, không phát cảnh báo thử tới điện thoại thật. **Chưa kiểm bản giao diện mới trên Safari/iPhone thật**; chuông khi khóa màn hình và chất lượng cảm biến không được suy ra từ bài kiểm tra bố cục này.

Chi tiết thiết kế và phạm vi chức năng: [PWA-MOBILE-UI.md](PWA-MOBILE-UI.md).
