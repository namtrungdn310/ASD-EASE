# Triển khai địa chỉ PWA cố định và cập nhật

03/12/2026 — nhánh `feature/pwa-stable-lan-updates`, xuất phát HEAD `2047a4b` kèm thay đổi local đã có. Giữ nguyên các thay đổi HR/AI/nhãn/báo cáo, không stage hoặc commit toàn workspace.

## Mốc 0

- Đọc kế hoạch, code cấu hình/launcher/gateway/SW/ghép nối hiện có.
- Tạo bản sao riêng code/config trước chỉnh sửa dưới `infra/pwa/local/rollback-stable-address/`, bị Git bỏ qua. Không sao chép/thay khóa CA/VAPID.
- Laptop đang có LAN `192.168.68.61`. Chưa có listener 5173/8443/8444 tại lúc bắt đầu; chưa đo baseline foreground/nhịp mạng trên iPhone trong lượt này.
- PWA IP hiện tại giữ nguyên cho tới khi kiểm chứng hostname trên điện thoại. Cấu hình hostname mới sẽ hỗ trợ chạy song song để thử trước khi chuyển origin chính.
- Chưa có bằng chứng nhận push thật trên màn hình khóa; không đánh PASS bằng trạng thái đăng ký.

## Mốc 1–3: tên LAN, HTTPS và launcher

- Đã cài `zeroconf 0.154.0`, `ifaddr 0.2.0` vào `.venv`; pin trong `scripts/requirements-local.txt`. Không thêm dependency mDNS vào container backend.
- Settings v2 sinh tên ổn định, tách IP bind; migration giữ origin IP cũ tới khi chuyển rõ. Giữ CA/VAPID; leaf tái sử dụng khi SAN/hạn phù hợp; thiếu key không tự rotate.
- Có kiểm hostname A/AAAA trước đăng ký và giám sát xung đột; gửi goodbye khi dừng có kiểm soát. Query multicast riêng ban đầu chưa nhận cache; đã bổ sung listener theo câu hỏi, kiểm lại lấy đúng `192.168.68.61`.
- Người dùng xác nhận Safari iPhone mở `https://asd-ease-c38ca56e.local:8443/#teacher` và vào trang ghép nối. Sau bằng chứng đó mới chạy `npm run pwa:setup -- --use-hostname` và restart launcher.
- Fingerprint CA vẫn `9a4e461d7b3f03f52dbd07904335218ec190eb8e4932334e53b25a792d279a1c`.
- `npm run pwa:doctor` đã xác nhận LAN, phân giải tên trên Windows, TLS theo DNS SAN và backend qua HTTPS. Lệnh không sửa cấu hình, không dùng operator token và không phát push.
- Một lần chạy thử gặp cổng có phiên khác chiếm. Không kill tùy tiện; người dùng đã Ctrl+C phiên cũ rồi chạy lại. Stop/restart launcher riêng đã giải phóng các cổng 5173/8443/8444.

## Mốc 4–5: build/cập nhật

- `pwa-build.mjs`: fingerprint, một build queue, debounce 500 ms, kiểm TypeScript, staging riêng, kiểm file/chunk trước publish và đổi pointer. Có lock chống hai builder cùng runtime; đóng có cleanup.
- Bản cũ còn phục vụ khi build lỗi. Giữ tối thiểu ba bản và asset trong thời gian lưu 24 giờ; giới hạn số bản 100 và ngưỡng lưu 512 MiB, vượt ngưỡng thì dừng build mới thay vì xóa asset đang còn hạn.
- Thử thực trên launcher/gateway: tạo file probe trong public → bản mới được build/phục vụ HTTPS trong **2112 ms**; xóa probe → trở lại build ID của nguồn trước đó. File probe đã xóa. Đây là một lượt đo build, không phải số đo độ trễ cảm biến/AI.
- Metadata `/version.json` không cache; app kiểm lúc mở/foreground và mỗi 30 giây khi visible. Worker cache theo build, kích hoạt/reload theo nút người dùng, không tự đổi origin/ghép lại.
- Nút cập nhật giữ giao diện hiện tại, dùng màu chung; bị chặn khi còn cảnh báo chưa xác nhận hoặc thao tác đang gửi. Chưa kiểm bằng mắt nút cập nhật trên iPhone sau migration; DOM/worker tests đã chạy.

## Mốc 6–7 và vòng cuối 04/12/2026

- Origin chính trên laptop đã đổi sang hostname sau khi người dùng thử Safari thành công. Việc cài biểu tượng PWA hostname, ghép lại và bật quyền một lần còn cần người dùng thao tác; PWA IP cũ không tự chuyển vùng lưu trữ/quyền.
- Đã cập nhật hướng dẫn setup/local, giữ nạp ESP riêng và ghi rõ giới hạn đổi mạng/hotspot. Không cài CA/firewall tự động, không sửa firmware/HR/model trong task này.
- Toàn bộ backend: **292 passed**. Frontend: **189 passed**, TypeScript/Vite production build đạt. Node scripts: **8 passed**. Compose và kiểm cú pháp đạt; không gọi CI GitHub.
- Frontend có một test cũ mong nhãn chung “Căng thẳng” tại 100%; đã sửa kỳ vọng thành “Cần theo dõi” đúng nhãn/ngưỡng người dùng chốt trước đó. Không sửa logic ngưỡng để làm test xanh.
- Test firmware launcher trong nhóm Node dùng command giả; log “nạp COM7” của test không phải nạp board thật. Không nạp ESP trong task này.
- Chưa thử chuyển LAN/IP thật, hai laptop cùng mạng, push thật màn hình khóa hoặc ACK trên iPhone sau cập nhật. Các ca đó là NOT_RUN; đổi IP giữ origin/CA/VAPID và luồng update đã được kiểm bằng fixture/phần mềm.
- Chưa commit/push: workspace còn chứa các thay đổi từ nhiều task trước. Chỉ tạo nhánh mới và giữ nguyên chúng; không gom tất cả vào commit PWA.

## Sửa trạng thái chuông trong trang — 04/12/2026

- Người dùng đã nhận thông báo iPhone khi PWA mở nhưng không nghe chuông; UI hiện đang bật ngay sau ghép nối, trước khi cấp quyền thông báo.
- Tìm thấy lỗi cụ thể trong `TeacherMobile.tsx`: sau await ghép nối, tự đặt `soundArmed=true`; `AudioContext.resume()` không được chờ/kiểm kết quả. Cờ bật không chứng minh trình phát đã chạy. Chưa kết luận đây là nguyên nhân duy nhất khiến loa iPhone im.
- Chuyển âm thanh sang `useAlertSound.ts`: cần lần chạm trực tiếp, chờ resume và kiểm running, phát tiếng xác nhận; timeout 4 giây; xử lý suspended/interrupted/closed, tắt/đóng trang không bị promise cũ bật lại. Đổi trạng thái UI khi bị gián đoạn, dọn oscillator/gain khi tắt.
- Giữ luồng Web Push và ngưỡng cảnh báo; không phát cảnh báo giả hoặc nạp firmware. Chuông trong trang vẫn lặp 4 giây khi có cảnh báo thật chưa xác nhận và người dùng đã bật chuông.
- Kiểm thử âm thanh bằng AudioContext giả, trang React thực và các bài push/ghép nối: **11 passed**; TypeScript đạt. Launcher đã build bản điện thoại mới; kiểm tra HTTPS/backend bằng `pwa:doctor` đạt. Chưa xác nhận tiếng loa trên iPhone sau bản sửa; màn hình khóa vẫn cần kiểm riêng.

## Sửa trễ sau 10/10 và tăng độ rõ chuông — 04/12/2026

- Tái hiện lỗi bằng test trước khi sửa: cửa sổ kết thúc 70000/80000 ms nhưng thời điểm chạy model 70007/80004 ms. Backend so hai thời điểm chạy tính toán nên thấy thiếu 3 ms, đồng thời chỉ xác nhận ở gói có sequence mới; có thể phải đợi thêm cả lượt AI kế tiếp. Cả hai ca tái hiện đều FAIL trên code cũ.
- Dùng khoảng cách hai cửa sổ dữ liệu thật để xác nhận hai kết quả, vẫn giữ thời gian HIGH thực đủ 10000 ms. Giữ xác nhận đã có qua các gói lặp để xử lý gói đến ngay trước hạn; không biến gói lặp thành lần suy luận mới. Reset bằng chứng khi mất liên tục, grace, đổi phiên/lượt/model. Không làm tròn 9,99 s lên 10 s trên API.
- Khi mở trang, poll trạng thái mỗi 500 ms sau khi request trước hoàn tất; chuông dựa trên active_alert từ backend, không chờ Web Push. Trang ẩn giảm poll xuống 5 s; thông báo nền vẫn do Web Push/hệ điều hành quản lý.
- Chuông trong trang: sáu tiếng hai cao độ luân phiên, sóng square, gain đỉnh 0,55 với khoảng nghỉ và bao âm; dừng nốt cũ trước mỗi lượt để không cộng chồng. Lặp mỗi 3 giây thay 4 giây. Không điều khiển âm lượng thông báo iOS hoặc chuông nền.
- Kiểm thử liên quan: **41 backend + 19 frontend đạt**, TypeScript đạt. Có test UI chuyển từ 9/10 sang cảnh báo và phát chuông ngay trong lượt poll kế tiếp, không có push; ACK hủy vòng chuông. Không chạy CI GitHub.
- Đọc thiết bị thật: có gói WARMING rồi GRACE/WAITING, chưa sinh inference mới trong lượt đọc; không ghi hardware PASS hay hứa âm lượng/độ trễ thực trên iPhone. Không sửa hoặc nạp HR/firmware trong lần này.
- Đã rebuild/restart backend bằng launcher; SHA-256 file cảnh báo trong container khớp workspace. Gateway HTTPS `/api/v1/health` và `/version.json` trả 200, build ID khớp bản đã publish. Người dùng cần cập nhật PWA và thử lại âm thanh/thời gian thực tế.

## Khắc phục nút cập nhật phiên bản — 04/12/2026

- Người dùng báo không cập nhật được phiên bản. Kiểm tra laptop: `/version.json`, `/sw.js`, manifest, offline và cả hai icon trả HTTPS 200, MIME đúng. Chưa có log trình duyệt iPhone để kết luận chính xác lỗi tại máy; tìm thấy đường cập nhật phụ thuộc hoàn toàn `registration.update()` rồi `controllerchange`, dễ kẹt ở worker dù HTML mới tải được.
- Tách cập nhật trang khỏi vòng đời worker: tải metadata và HTML no-store, xác minh cùng build ID, thử lại một lần nếu vừa publish, rồi chuyển trang cùng origin/hash kèm query build. Chỉ thực hiện khi người dùng bấm và không có cảnh báo chờ xử lý. Worker được yêu cầu cập nhật riêng, không chặn trang; không unregister, xóa cache/cookie hoặc đăng ký push.
- HTML lỗi/mạng lỗi không chuyển trang; bỏ qua kết quả sau unmount, có cảnh báo mới thì không reload. **15 kiểm thử update/worker/push đạt**. Người dùng đang ở code nút cũ cần đóng hẳn PWA rồi mở lại một lần; kiểm tra thực tế trên iPhone vẫn chờ xác nhận.

## Chuông kèn do người dùng chọn — 04/12/2026

- Nguồn người dùng gửi: https://www.youtube.com/watch?v=O3md2FtWMrY — “Nhạc chuông độc lạ: Báo thức Quân Đội”, PHÙNG THÁI TRINH. Chỉ lấy đoạn 6 giây đầu, không đưa toàn bộ bản 28 giây vào dự án.
- Tệp `frontend/src/assets/audio/teacher-reveille.mp3`: mono 44,1 kHz, khoảng 48,5 KB, cân âm lượng, làm mềm đầu/cuối. FFmpeg kiểm tra giải mã MP3 đạt. Vite đóng gói URL theo hash; không phát nhúng YouTube, không gửi người dùng sang dịch vụ bên ngoài khi có cảnh báo.
- Bật chuông: resume ngay trong lần chạm, tải/giải mã tệp với timeout; chỉ báo sẵn sàng khi cả hai thành công. Phát thử đầu đoạn 1,2 giây. Cảnh báo phát trọn đoạn 6 giây, lặp mỗi 7 giây; không cộng chồng hoặc cắt giữa đoạn. ACK/tắt chuông/unmount dừng nguồn đang phát ngay.
- Bỏ nhánh tạo âm square luân phiên trước đó; các bản nghe thử cũ chỉ nằm trong thư mục local bị Git bỏ qua, không được import vào sản phẩm. Không sửa firmware, model, ngưỡng hoặc bộ đếm cảnh báo.
- **25 kiểm thử âm thanh/update/worker/push đạt**, TypeScript đạt. Có ca tệp tải lỗi/không giải mã được, chưa giải mã xong không báo bật, không phát chồng và ACK dừng file. Loa iPhone và âm thông báo hệ điều hành cần kiểm thực tế riêng; âm này chỉ thuộc trang đang mở.

## Mở rộng đoạn kèn 0–13 giây theo lựa chọn người dùng — 04/12/2026

- Thay tệp bằng đoạn đầu đến giây 13, MP3 104532 byte; ffprobe xác nhận 13,000 giây, giải mã bằng FFmpeg đạt. Không đưa cả bản gốc vào dự án.
- Cả nghe thử khi bật chuông và cảnh báo đều phát hết đoạn. Chu kỳ lặp 14 giây; nếu nguồn trước vẫn phát thì bỏ qua tick lặp, không cắt để phát lại từ đầu. ACK/tắt/unmount vẫn dừng ngay.
- **17 kiểm thử âm thanh/cập nhật đạt**, TypeScript đạt; thêm xác nhận nghe thử đủ 13 giây, tick sớm không dừng nguồn và có thể phát lại sau onended. Cần cập nhật PWA để nhận file/logic mới; chưa xác nhận lượt phát này trên iPhone thật.

## Hoàn thiện giao diện mobile — 04/12/2026

- Dùng skill `ui-ux-pro-max`, giữ màu/logo và bộ thành phần Dashboard. Ba trang Theo dõi / Báo cáo / Cài đặt; bỏ các khối hướng dẫn ngưỡng và lịch sử lặp trên trang theo dõi.
- Bốn cảm biến có số đo, ba trục IMU, biểu đồ 60 giây và badge mẫu/% thật. Dự đoán dùng chung cách tính hiệu chuẩn, ân hạn, thời lượng trạng thái và nhịp duy trì; không sửa thuật toán HR/model/firmware.
- Báo cáo dùng lại bộ lọc, phân trang và snapshot đã lưu. Giáo viên được đọc trong phạm vi ghép nối; API sự kiện gốc và xóa báo cáo giữ quyền người vận hành. Không tự cấp phiên operator khi trang giáo viên thử đọc báo cáo ở localhost.
- Cảnh báo chưa ACK vẫn xử lý ở cả ba trang; giữ chuông 13 giây, hoãn 3 phút và dừng khi ACK. Các cảnh báo cũ chưa ACK có thể xác nhận tại Báo cáo. Nút chuông và cảnh báo ghim khi cuộn. Chuyển trang nhẹ 150ms, tôn trọng giảm chuyển động.
- Kiểm thử liên quan: 46 frontend và 38 backend đạt; TypeScript đạt. Chromium ở 320/390/430/768px với fixture tách khỏi backend thật: không tràn ngang, thanh điều hướng đúng vị trí, đổi trang/nhận cảnh báo/ẩn số đo cũ đạt. Đã kiểm tra cả bản build HTTPS ở địa chỉ PWA cố định. Các biểu đồ mobile tự bớt nhãn thời gian khi thiếu chỗ, không đổi dữ liệu/cửa sổ; Dashboard giữ cách chia nhãn hiện có.
- `pwa:doctor`: LAN/DNS/chứng chỉ/gateway/backend qua HTTPS đạt. Chưa nghiệm thu bản bố cục mới trên iPhone thật hoặc đo lại cảm biến. Hướng dẫn tại [PWA-MOBILE-UI.md](PWA-MOBILE-UI.md).


## Đồng bộ cảnh báo và rút gọn mobile — 05/12/2026

- Thay thế giao diện mobile cũ ở mục trên: chỉ Theo dõi hiện khung cảnh báo trực tiếp; Báo cáo bỏ khung Cần xác nhận. Chuông vẫn xử lý xuyên trang, chỉ dựa cảnh báo đúng thiết bị/lượt đo/model; không hồi sinh cảnh báo cũ trong hiệu chuẩn.
- Cài đặt bỏ Hiển thị, giữ sáng màn hình và mục Thông báo. Bật thông báo lần đầu qua nút gọn trên header; sau khi đăng ký thành công, chuông mặc định bật. Chuẩn bị audio ngay trong lần chạm trước khi hỏi quyền iOS, không phát tiếng thử. Tắt thủ công được giữ qua polling/đổi trang. iOS chặn audio thì báo đúng và thử lại ở lần chạm tiếp theo, không giả báo đã bật.
- Theo dõi có 4 thẻ số gọn 2 cột, đơn vị, badge mẫu/% và trục IMU; bỏ biểu đồ mobile tại trang này. Biểu đồ laptop và snapshot Báo cáo giữ nguyên. Nhịp duy trì vẫn được phân biệt bằng chữ, không biến thành HR đo mới.
- Khung cảnh báo dùng chung thêm xác suất đỉnh và giờ đạt đỉnh. Backend lưu đỉnh, chỉ tăng với inference mới trong cùng mức HIGH/lượt đo, giữ ACK khi đỉnh tăng hoặc khởi động lại. Không tạo thêm cảnh báo/Push khi đỉnh tăng. API có fallback cho bản ghi cũ.
- ACK laptop/điện thoại cập nhật ngay từ phản hồi đã lưu, bỏ poll cũ đến trễ; bên kia đồng bộ qua API chung. Phản hồi thành công trên mobile: “Đã xác nhận · Đã đồng bộ”, một dòng xanh lá.
- PWA kiểm tra bản mới mỗi 5 giây và khi focus/pageshow/online/hiện lại. Chỉ thao tác xác nhận đang gửi mới tạm chặn modal; cảnh báo chưa ACK không ẩn modal vô hạn. Cập nhật vẫn cần bấm, giữ cookie, ghép nối và subscription.
- Kiểm thử: 60 frontend liên quan và 50 backend liên quan đạt; kiểm lại 11 ca lifecycle sau bổ sung đỉnh qua restart đạt. TypeScript/Vite build đạt. Backend riêng của dự án đã dựng/chạy lại healthy; API live có đủ trường đỉnh. HTTPS metadata và HTML khớp build, trả 200. Không chạy toàn CI, không nạp firmware; không đổi HR/model/ngưỡng.
- Chưa kiểm chứng giao diện/âm thanh trên iPhone thật trong lượt này: không có browser kết nối để kiểm tra trực quan. Người dùng cần nhận bản PWA mới rồi thử tắt/bật chuông, chuyển 3 trang và xác nhận từ hai phía.


### Sửa mở chuông sau cập nhật — 05/12/2026

- Khi AudioContext còn chờ thao tác, nút Bật chuông vẫn bấm được để thử ngay trong lần chạm; chỉ khóa khi đang tải/giải mã với audio đã chạy. Bật tự động không giữ nút ở trạng thái chờ 4 giây bắt buộc.
- Mobile dùng click thay pointerdown để thử mở lại audio; bỏ qua nút chuông/thông báo có handler riêng, tránh cùng một lần chạm bị xử lý hai lần. Không tạo lại bộ phát đang chạy chỉ vì file còn đang giải mã. Tắt thủ công vẫn được giữ qua chuyển trang, bật không phát âm thử.
- 22 kiểm thử âm thanh/thông báo và TypeScript đạt. Kiểm thử mô phỏng autoplay bị treo, bấm chuông ngay sau mở lại, tự mở qua thao tác điều hướng và giữ tắt thủ công; chưa nghe xác nhận trên iPhone thật trong lượt này.


### Phân biệt chờ kích hoạt và lỗi chuông lúc mở Theo dõi — 05/12/2026

- Mở ứng dụng chưa có thao tác: nếu file đã tải nhưng AudioContext tự động vẫn bị treo, trả trạng thái nội bộ gesture, hiển thị Bật chuông; không báo Chuông chưa sẵn sàng và không giả báo đã bật. Đóng context tự tạo bị kẹt để tạo lại trong lần chạm thực tiếp theo ngay tại Theo dõi. Áp dụng cả khi iOS đang chờ giải mã sau tải.
- Chỉ lỗi tải/giải mã, không hỗ trợ hoặc thử thủ công thất bại mới giữ báo lỗi thật. Không che lỗi file bằng trạng thái chờ. Chuông vẫn chỉ phát theo cảnh báo đã xác nhận, tắt thủ công được giữ.
- 26 kiểm thử âm thanh/thông báo và TypeScript đạt; có kiểm thử trang TeacherMobile production: ghép/Push đã có, mở thẳng Theo dõi, chờ quá timeout không hiện lỗi giả, bật tại chỗ không điều hướng. Kiểm thêm context cũ đóng, tải/giải mã lỗi không bị che và không phát âm thử. Chưa xác nhận trực tiếp trên iPhone thật.


### Kích hoạt âm thanh ngay tại Theo dõi — 05/12/2026

- Bổ sung touchend để vùng số liệu chỉ đọc trên Theo dõi cũng có thể mở audio; không phụ thuộc click của liên kết chuyển Báo cáo/Cài đặt. Listener passive, không chặn cuộn. Nút chuông/thông báo vẫn tự xử lý, không bị tự bật lại khi người dùng đã tắt.
- Click sau touchend được bỏ qua chỉ khi bộ phát đã thoát trạng thái chờ kích hoạt; nếu iOS chưa nhận touchend, vẫn dùng click tiếp theo để thử mở trong thao tác hợp lệ.
- 28 kiểm thử âm thanh/thông báo và TypeScript đạt. Mô phỏng chạm thẻ Theo dõi, click tương thích, không điều hướng, không phát thử và giữ tắt thủ công. Chưa xác nhận trực tiếp trên iPhone thật. Không cam kết tự mở audio sau reload khi chưa có thao tác trong tài liệu mới; nhấn biểu tượng PWA hoặc Cập nhật ở tài liệu cũ không thay thế được quyền kích hoạt của tài liệu mới.


### Rà soát khởi động âm thanh trên mọi trang — 05/12/2026

- Xác nhận từ mô tả mới: lỗi xảy ra khi mở/cập nhật PWA ở mọi trang; không riêng Theo dõi. Hook chuông và header nằm ngoài vùng đổi trang, không có bộ phát riêng cho Báo cáo/Cài đặt. Lần chạm đổi tab trước đây gọi cơ chế thử lại toàn cục.
- Tái hiện bằng kiểm thử trước khi sửa: khởi động muộn bị hủy sau 4 giây, giao diện không tự nhận kết quả sẵn sàng sau đó; trở lại foreground không gọi lại resume. Đây là lỗi trong luồng ứng dụng, không thể quy hết cho quyền iOS.
- Tách hai bước: kích hoạt chờ 4 giây chuyển sang trạng thái chờ thao tác, giữ bộ phát/file/listener; tải và giải mã có thời hạn riêng 15 giây. File giải mã xong hoặc statechange chuyển running đều tự đồng bộ header, không phụ thuộc trang hay resume promise trả kết quả muộn. Chỉ chuyển xanh khi đồng thời có file hợp lệ và bộ phát running.
- Thử khôi phục khi pageshow/focus/visibilitychange/online, gộp sự kiện sát nhau; giữ lựa chọn tắt thủ công. Không phát âm thử và không thay điều kiện cảnh báo. Mute/unmount/lỗi file hủy tài nguyên, bỏ qua callback cũ.
- Kiểm chứng: 55 kiểm thử liên quan đạt, gồm tải chậm, giải mã chậm, running đến muộn, promise resume chưa trả, mở ở ba trang, foreground khi sự kiện statechange đến chậm, lỗi file thật, mute, hủy tác vụ, đồng bộ cảnh báo và cập nhật PWA. Build production đạt. Chưa kiểm chứng trực tiếp trên iPhone thật; môi trường hiện không có trình duyệt kết nối. Giới hạn user activation của iOS vẫn còn nếu trình duyệt thực sự chưa cho phép âm thanh.


### Rút gọn theo dõi mobile và xóa báo cáo — 05/12/2026

- Khung tên/trạng thái ESP và chọn thiết bị chỉ nằm trong Cài đặt. Bỏ ở Theo dõi/Báo cáo; giữ cùng thiết bị được chọn qua các trang.
- Bốn thẻ Theo dõi chỉ còn tên, số tổng hợp và đơn vị, bố cục hai cột. Bỏ icon, chất lượng, số mẫu, trục và dòng phụ. Giá trị HR duy trì giữ màu phân biệt; không thay thuật toán/tính tuổi dữ liệu.
- Bộ lọc Tất cả có Xóa tất cả, dùng hộp xác nhận chung. API riêng cho người vận hành/điện thoại đã ghép, giới hạn thiết bị, Origin, phiên và snapshot xác nhận. Ngày/tháng vẫn giữ quyền cũ. Không thực hiện xóa dữ liệu thật trong quá trình phát triển.
- 45 kiểm thử frontend liên quan và 16 kiểm thử backend đạt; TypeScript đạt. Kiểm thao tác xác nhận/xóa/tải lại danh sách, giữ snapshot/gói mới/thiết bị khác, từ chối quyền ngoài phạm vi và xác nhận cũ.

### Hoàn thiện báo cáo và trạng thái mobile — 05/12/2026

- Đổi Cài đặt thành Thông tin, giữ route cũ để liên kết/PWA đang cài tiếp tục hoạt động. Nhãn AI chỉ Chờ đo/Đang hoạt động; hiệu chuẩn hiện Đang hoạt động và giữ đếm ngược 60 giây trong nội dung.
- Báo cáo mobile lấy 2 bản ghi mỗi trang, desktop vẫn 10. Chạm một lần vào bản ghi, kể cả bản đang chọn, cuộn xuống chi tiết sau khi snapshot tải xong. Polling không tự cuộn. Mỗi biểu đồ có vùng vẽ 200 px riêng, phần chi tiết giãn theo ba biểu đồ, không bị ép bởi grid desktop.
- Mobile có Xóa tất cả/ngày này/tháng này, cùng xác nhận số bản ghi và phạm vi. Backend kiểm tra thiết bị được ghép, Origin, phiên và revision; giữ snapshot cảm biến, nhãn, thiết bị khác và gói đến sau mốc xác nhận. Chưa xóa dữ liệu thực tế.
- Tách yêu cầu hỗ trợ chưa xác nhận khỏi trạng thái đo: pending_alert lưu DB, còn sau GRACE, đổi lượt, hết live hoặc backend khởi động lại; chỉ gỡ sau ACK đã lưu. Giữ nguyên điều kiện chuông/dấu đỏ theo đúng lượt live, không khởi động lại báo động cũ trong hiệu chuẩn. ACK lỗi DB khôi phục trạng thái, ACK từ laptop/mobile đồng bộ bằng polling hiện có.
- Xác suất hiển thị đến 0,1%, bỏ phần dư để không làm tròn vượt ngưỡng (89,6781% hiện 89,6%; đúng 90% mới hiện 90%). Không thay model hay ngưỡng/hysteresis.
- Sửa chặn phát hành PWA khi đã có 101 bản nhỏ nhưng mới dùng 100 MiB: giới hạn tối đa 512 bản, vẫn giới hạn 512 MiB và giữ tài nguyên cũ ít nhất 24 giờ. Không xóa bản cũ để ép cập nhật.
- Kiểm chứng: 72 kiểm thử frontend liên quan + kiểm thử riêng nhãn hiệu chuẩn desktop đạt; 34 kiểm thử backend và 6 kiểm thử build/gateway PWA đạt. TypeScript và production build đạt. Web 5173, HTTPS 8443, CA/tên miền cố định và asset mobile mới đã kiểm qua HTTP/TLS. Backend đã khởi động lại với API mới; chưa kiểm trực tiếp trên iPhone. Không thay hoặc nạp firmware.
