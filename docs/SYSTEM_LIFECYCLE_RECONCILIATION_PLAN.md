# Kế hoạch nối lại và hoàn thiện các luồng hệ thống

Ngày: **03/12/2026, giờ Việt Nam**. Trung đã yêu cầu lập kế hoạch và sau đó tự triển khai từng phần, kiểm thử đến hết phần công việc có thể thực hiện. Không cần chờ duyệt từng file/nhóm. Nhật ký riêng: [SYSTEM_LIFECYCLE_EXECUTION.md](SYSTEM_LIFECYCLE_EXECUTION.md).

Tài liệu này bổ sung và ưu tiên hơn các quyết định tương ứng trong [kế hoạch hardening](SYSTEM_HARDENING_PLAN.md). Không sửa ngược báo cáo khoa học, dữ liệu, output notebook hoặc bằng chứng lịch sử để làm như bản cũ đã đúng.

## 1. Mục tiêu, điểm xuất phát và ranh giới

Hoàn thiện luồng cảm biến → RR/Kalman → shared32 → MQTT → BE/DB → WS → Dashboard/báo cáo/điện thoại/thu nhãn. Trọng tâm là logic cũ được giữ đúng khi đổi model, không chỉ từng module chạy riêng.

- Nhánh đang làm: `feature/system-hardening`, PR nháp #25 vào dev. Working tree có bản sửa lifecycle chưa commit; không reset/stash/ghi đè hoặc coi HEAD là toàn bộ code hiện tại.
- Model giữ Extra Trees `shared_stress_all15_wesad_refit_v1`; feature `shared-stress-1hz-v1`, 32 đầu vào, 39 nội bộ. Giữ hash artifact, notebook07–14, WESAD/REAL_P01–P03/THCS001–012 và nhãn đã chốt.
- Giữ bộ dò RR chính, cấu hình cảm biến và giao diện hiện tại. Không thay detector, ép HR về nhịp nghỉ, tăng TTL/điểm chất lượng hoặc điền số giả để có đường liên tục.
- Giữ `npm run dev` mở dịch vụ/web, chọn thiết bị rồi Kết nối. Không tự flash khi mở web. `npm run device:flash` là thao tác riêng.
- Giữ sidebar, bốn thẻ, thẻ AI và trang báo cáo; chart60s, 6 khoảng10s, 7 mốc. Số mẫu/chất lượng thuộc cửa sổ8s, không phải số gói hoặc số nhịp.
- Không gửi Telegram thật đến người khác trong kiểm tự động. Dùng HTTP giả lập có kiểm nội dung; việc gửi thật cần người nhận/đích thử được chỉ định.
- Chỉ bàn giao đúng bằng chứng: compile/native không thay ESP; hook/DOM không thay visual/paint; dữ liệu đã học không trở lại thành test độc lập.

## 2. Các quyết định hành vi phải khóa

### 2.1 Tách ba loại trạng thái

1. **Kết nối theo dõi:** chưa kết nối/đang kết nối/đã kết nối/stale/thử lại. FE quyết định bằng phiên WS và gói mới đúng thiết bị.
2. **Vòng đời đo:** chờ đo, tích lũy60s, sẵn sàng, ân hạn5s, chờ tín hiệu, reset/lỗi. ESP quyết định; mất mạng được đánh dấu riêng, không biến thành bình thường.
3. **Mức cảnh báo:** Bình thường/Vừa/Cao, chỉ có ý nghĩa khi kết quả đo hợp lệ. ESP tính policy; backend giữ continuity/gửi/xác nhận; FE không tự suy lại.

Chuyển Bình thường ↔ Vừa ↔ Cao không reset60s và không sinh ân hạn5s. Chỉ chuyển điều kiện đo mới tác động vòng đời đo. Bình thường không đồng nghĩa chưa đo; `NONE` khi chưa có bằng chứng không được trình bày là người đeo đã bình thường.

### 2.2 Ngưỡng Trung chốt

So sánh xác suất chính sách trước khi làm tròn để hiển thị. Không suy mức từ phần trăm nguyên trên UI.

| Mức trước | Xác suất p | Mức sau |
|---|---|---|
| Bình thường | p <0,80 | Bình thường |
| Bình thường | 0,80 ≤p <0,90 | Vừa |
| Bình thường | p ≥0,90 | Cao |
| Vừa | p ≤0,65 | Bình thường |
| Vừa | 0,65 <p <0,90 | Vừa |
| Vừa | p ≥0,90 | Cao |
| Cao | p ≤0,65 | Bình thường |
| Cao | 0,65 <p ≤0,85 | Vừa |
| Cao | p >0,85 | Cao |

Các khoảng là số thực: 79,9%;80%;85%;85,1%;89,9%;90% phải được kiểm đúng biên. Không hiểu “80–89%” là loại bỏ89,5%.

Ngưỡng phân lớp0,44 của thí nghiệm/model vẫn lưu để tái hiện kết quả nhị phân. **Không dùng0,44 làm ngưỡng hiển thị Căng thẳng vừa.** Hành vi mới phải có policy version mới; giữ raw probability/lớp model riêng với mức cảnh báo. Một model nhị phân không tự trở thành model học ba mức nghiêm trọng.

### 2.3 Hai kết quả AI và điều kiện10s

- Cửa sổ đầu vào:60s. Bước tính:10s. “Hai cửa sổ cập nhật =10s” được triển khai là **hai kết quả suy luận khác ID, liên tiếp, cách nhau đủ10s**, không phải120s dữ liệu và không tự đổi stride thành5s.
- Lần đầu vào Cao là mốc bắt đầu. Lần tiếp theo vẫn Cao, đủ10s, cùng boot/lần đo/policy và không có gián đoạn điều kiện đo: tạo một cảnh báo.
- 92% tại t0 →87% tại t10: giữ Cao và đủ điều kiện. 92% →85%: hạ Vừa, hủy đếm. 92% →65%: Bình thường, hủy đếm.
- Telemetry lặp1Hz, PUBACK, API poll hoặc đồng hồ FE hết10s không thay kết quả AI mới. Không báo ở t10 chỉ vì đã nhận lặp lại sequence cũ.
- Ân hạn mất tiếp xúc/HR hoặc khoảng mất dữ liệu vượt budget continuity làm đứt điều kiện “liên tục”. Giữ kết quả hiển thị có đánh dấu, hủy đếm chưa báo; sau phục hồi cần kết quả mới làm mốc. Không bắt hiệu chuẩn60s lại nếu vẫn trong ân hạn.
- Giữ cooldown120s, xác nhận và tạm hoãn3 phút mặc định đang có; không tạo tầng chờ10s thứ hai. Một episode chỉ gửi một lần; retry/gói trùng không nhân cảnh báo.
- Nếu không quan sát được kết quả trung gian vì mất mạng, không khẳng định Cao liên tục. Khôi phục bằng telemetry mới, không phát lại backlog để làm đủ thời gian.

### 2.4 Đồng hồ60s,5s,15s,3s

| Đồng hồ | Ý nghĩa và nguồn |
|---|---|
| 60s | Tích lũy cửa sổ đo, theo monotonic ESP; không theo số gói FE |
| Khoảng5s | Ân hạn đo hiện có5200ms, UI hiển thị5→1; giữ riêng với thời gian chờ HR15s |
| 15s trong AI | Cho phép gián đoạn HR ngắn theo mốc nhịp thật; không điền HR vào bin thiếu |
| Tối đa15s trên FE | Chỉ duy trì/vẽ nét đứt có tuổi từ HR thật, không đẩy vào BE/AI/dataset; dừng khi xác nhận không tiếp xúc |
| 3s | TTL HR được coi là mới, không phải delay bắt nhịp hoặc hiệu chuẩn |
| 10s | Bước suy luận và thời gian xác nhận Cao theo hai kết quả, không phải cửa sổ chất lượng8s |

60s chỉ khởi động khi có điều kiện tiếp xúc hiện hữu theo logic đã duyệt; không yêu cầu60s HR liên tục hoặc thêm cổng30% HR của model cũ. Nếu đủ thời gian nhưng chưa có HR hợp lệ, chờ tín hiệu rõ ràng, không treo ở “hiệu chuẩn0s”, không bịa dự đoán.

Mất tiếp xúc ngắn: đóng băng tiến độ60s và giữ kết quả trước có nhãn ân hạn. Hết5200ms: xóa cửa sổ/tier, Chưa đo/Chưa xác định. Bắt lại sau hết hạn: bắt đầu60s mới. Khôi phục trước hạn: tiếp tục cửa sổ theo timestamp thật, không nén khoảng thiếu.

FE suy countdown còn lại từ snapshot ESP cộng thời gian monotonic đã trôi sau lúc nhận; không tự chuyển Bình thường/Vừa/Cao. Khi mất freshness, dừng trình bày kết quả hiện tại. Kiểm kĩ ranh giới0ms/1ms/1000ms/5200ms và các nhánh READY↔GRACE↔WARMING↔WAITING.

## 3. Bảng giữ, thay và bỏ

| Thành phần | Quyết định |
|---|---|
| RR/Kalman, LED, FIFO, GPIO, source model | Giữ; chỉ sửa lỗi đã tái hiện và có đối chứng |
| Shared32 numeric extractor, trọng số, recipe | Giữ hash/công thức; policy bên ngoài có phiên bản riêng |
| Vòng đời60s/5s/15s | Nối đầy đủ vào shared32 và toàn bộ consumer |
| FE suy countdown bằng đếm gói/đổi xác suất | Bỏ khỏi luồng mới; compatibility cũ có ranh giới, không thành nguồn chính |
| Tier từ rawp0,44 hoặc tự chia90% trong báo cáo | Bỏ cho policy mới; dùng tier được lưu từ đúng lần suy luận |
| Reset lạc quan, che ba gói | Thay bằng ACK thực thi + định danh lần đo và rào gói cũ |
| Chưa xác định/mất dữ liệu = đã bình thường | Bỏ; giữ trạng thái đo chưa biết và cảnh báo chưa xác nhận |
| Khả năng HR dựa đuôi tên firmware | Thay bằng capability/version hợp đồng, giữ adapter cho dữ liệu lịch sử |
| Worker PPG RED/IR/motion | Giữ vì còn cung cấp SQI; không xóa nhầm do không làm nguồn HR chính |
| Quiet-hand/impact sửa xác suất của model36 | Không mang vào Extra Trees; giữ trong rollback có chủ đích |
| Snapshot gán nhãn | Giữ bền và missing, không phụ thuộc có dự đoán/HR |
| Raw waveform | Hoàn thiện transport riêng, không giả snapshot1Hz là raw50Hz |
| Dataset/notebook/manifest/trace tham chiếu | Giữ; không gọi là ghost chỉ vì không chạy trên ESP |
| Poll chồng, tải lặp toàn bộ capture, tên thiết bị giả | Bỏ/thay bằng request có scope, cache/revision và registry thật |

## 4. Kiến trúc hợp đồng cần bổ sung

- Khóa bảng chuyển trạng thái và fixtures dùng chung C++/Python/TS, bao gồm cùng precision quyết định sát biên. Nếu cần canonical probability phải định nghĩa/làm tròn đúng một lần và version hóa; không đổi trọng số hoặc ngưỡng nghiên cứu.
- Dùng `policy_version` mới, ví dụ `shared-alert-v2`; feature/model version giữ. Không viết hành vi mới dưới nhãn policy cũ.
- Lifecycle mới có trạng thái đo tường minh, định danh lần đo, mốc bắt đầu/kết thúc cửa sổ, tiến độ/next inference/grace, timestamp HR thật hoặc tuổi HR đo tại mốc boot. Chọn schema version tăng tương ứng, không âm thầm thêm trường vào object `extra=forbid` hiện có.
- `measurement_id`: mới mỗi lần reset/hết ân hạn/đổi người, giữ qua reconnect; boot mới luôn tách scope. `sequence` vẫn tăng đơn điệu trong boot, không reset về0 để né cursor.
- Phân biệt nguyên nhân reset: đo lại cùng người/đổi người/HR hết hạn/no-contact/boot. Không đưa tên, thông tin ASD/giới tính vào telemetry hoặc model.
- Lớp model nhị phân/raw probability và `alert_tier` là hai trường nghĩa khác nhau. Với policy mới, Dashboard/`prediction.state` ứng dụng phải phản ánh đúng Bình thường/Vừa/Cao và trạng thái đo; lưu riêng lớp raw nếu cần tra cứu. Adapter lịch sử không viết lại dữ liệu cũ.
- Backend xác thực quan hệ `window_end ≤ evaluated_at ≤ observed_at`, chiều dài cửa sổ, measurement/sequence/tier/probability/state. Chỉ chặn mâu thuẫn giao thức, không thêm ngưỡng chất lượng cản HR.
- Backend trả snapshot cảnh báo có scope/tuổi/trạng thái continuity, mốc và ID kết quả đang xác nhận, thời gian đã giữ, trạng thái gửi/ACK/snooze. FE dùng dữ liệu này thay bộ đếm riêng.
- Lưu ranh giới lần đo trong history/capture/report index. Session theo boot và lần đo theo người là hai khái niệm riêng; không ép mỗi reconnect thành một session DB mới.

## 5. Trình tự triển khai và đầu ra từng phần

### P0 — Khóa baseline, tái hiện lỗi, chốt hợp đồng

1. Lưu diff/manifest của working tree, bản đang nạp và cấu hình build không chứa secret. Không nhận bản sửa local là đã triển khai trên board.
2. Viết test tái hiện các lỗi: no-wear predict, mất forecast theo tên, reset giữ metadata cũ, HIGH0/10, UNKNOWN→calmed, bảng sai tier, modal chuyển lượt giữ nhãn, metadata timeline mâu thuẫn.
3. Viết contract/fixtures policy/lifecycle/reset/alert mới, adapter cũ và ma trận phiên bản; xác nhận các producer/consumer đều có caller.
4. Ghi baseline độ trễ/queue/CPU/heap từ bằng chứng có thật, không yêu cầu thu sinh học mới ở bước này.

File: `docs/API_CONTRACT.md`, `docs/contracts/`, `backend/app/schemas/inference.py`, `ingestion.py`, `frontend/src/types/telemetry.ts`, `parseTelemetry.ts`, native fixtures/tests. Tài liệu frozen khoa học không đổi; thêm hợp đồng vận hành mới.

Nghiệm thu: từng lỗi có bài tái hiện; packet mới qua C++→Pydantic→TS không đổi nghĩa; mẫu cũ còn đọc được.

### P1 — Firmware: vòng đời đo và policy thống nhất

1. Tách policy chuyển tier/lifecycle khỏi lớp model36; dùng helper nhỏ độc lập thay include model cũ chỉ để lấy enum/hàm.
2. Nối warmup/contact/grace/HR allowance vào shared32. Đồng hồ đơn điệu64bit, không reset khi probability/tier đổi, không cộng thời gian mất tiếp xúc thành tiến độ đo hợp lệ.
3. Sinh measurement ID và lifecycle rõ ràng. Chỉ tăng inference ID khi chạy model thật, không tăng do publish/countdown.
4. Áp ngưỡng mục2.2; đổi trạng thái ứng dụng theo policy mới, giữ xác suất/model class nguyên nghĩa nghiên cứu.
5. Reset cùng người: xóa AI/GSR feature baseline và sinh measurement mới, giữ driver/Kalman nếu còn hợp lệ. Đổi người: thêm xóa prior HR/Kalman/PPG phụ thuộc người, đóng ranh giới thu; giữ cảm biến/network hoạt động. Không áp reset toàn bộ lên mọi reconnect.
6. ACK reset chỉ sau sensing hoàn tất và snapshot lần đo mới sẵn sàng; chống nhận lệnh trùng. Không để ACK đi trước snapshot rồi gửi lại gói cũ như kết quả mới.
7. Giữ timestamp HR gốc qua serializer. Forecast/held không được thành observation mới.
8. Gỡ tính toán impact khỏi profile shared nếu chỉ phục vụ model36; không bỏ SQI/motion worker còn dùng. Chỉ nhận tối ưu nếu đo được lợi ích và không đổi HR/parity.

File: `processing/shared_edge_ai.h`, `shared_features.h` (chỉ phần cần cho ranh giới, không đổi toán), helper policy/lifecycle mới, `edge_ai_inference.h`, `hr_stability.h`, `main.cpp`, communication snapshot/serializer/session protocol.

Nghiệm thu: native state machine fake-clock, reset/retry/reconnect, không đeo, HR ngắt ngắn/dài, biên60s/5200ms; model parity giữ; build có/không credential và rollback env.

### P2 — Backend: continuity và cảnh báo giáo viên

1. Validate/persist metadata mới trước broadcast, thêm migration có backup nếu cần. Cùng boot khác measurement không được nối episode hoặc HIGH timer.
2. Cảnh báo dựa hai inference mới liên tiếp, timestamp thiết bị chênh đủ10s và continuity đo hợp lệ. Dùng đồng hồ host để kiểm tuổi nhận, không trộn epoch/boot/UTC.
3. Gói lặp không tính thêm bằng chứng. Nếu chưa có inference thứ hai tại t10, trạng thái là chờ xác nhận, không báo từ timer đơn thuần.
4. Grace, stale, reset, sensor unavailable, scope đổi: hủy pending hold nhưng không tự gắn người đeo đã bình thường hoặc xóa cảnh báo chưa ACK.
5. Khôi phục ngắn giữ model window; cảnh báo bắt đầu lại bằng kết quả mới sau gián đoạn. Không cộng thời gian mất gói hoặc backend tắt thành10s.
6. Chốt một freshness budget công khai cho trạng thái live/continuity; đối chiếu5s live đang có và2,5s alert hiện tại. Không thêm điều kiện gắt hơn âm thầm; kiểm gap rơi1–2 gói, >budget, đổi nonce và replay cũ.
7. Persist ý định gửi trước dispatch; source DEVICE, scope giáo viên, idempotency, cooldown/snooze/ack giữ. Gửi UNKNOWN không tự retry mù gây trùng; retry lỗi chắc chắn chưa giao có giới hạn.
8. Thống nhất ownership của tracker giữa worker/callback/API; tránh thread sửa state mà event loop đang dùng. Bổ sung status snapshot với clock/sequence/measurement/error.

File: `teacher_alert_service.py`, `mqtt_runtime.py`, `telemetry_service.py`, alert/device API, DB/migrations, teacher security và fault tests.

Nghiệm thu: golden threshold tests; HIGH t0/t10,86%/85%/65%; sequence lặp; grace/stale/restart; lưu lỗi không gửi trước commit; không có Telegram thật từ kiểm tự động.

### P3 — FE: countdown, reset, forecast và điện thoại

1. FE lấy lifecycle chính thức; bỏ đếm gói/suy trạng thái từ số HR hoặc đổi xác suất cho bản mới. Compatibility cũ được cô lập và gắn rõ phiên bản.
2. Hiệu chuẩn và grace là hai timer loại trừ nhau; hết timer không tự sinh NORMAL/ATTENTION. Không hiện0s vô hạn, nhảy60s khi đổi tier hoặc dựng5s từ null HR đơn lẻ.
3. Nội suy thời gian hiển thị bằng `performance.now` tính từ lúc nhận snapshot; frame tới muộn không làm timer tăng ngược. Tab ngủ/resume chờ gói mới; không cộng giờ hệ thống vào thời gian đo.
4. Reset có pending/error/APPLIED, rồi chờ measurement mới. Từ chối gói measurement cũ đến sau ACK. Không giữ metadataHIGH/window60 trong preview reset.
5. Forecast15s dùng timestamp HR thật, capability version; dừng ở confirmed no-contact/offline/đổi người, không chạm số liệu gốc hoặc count mẫu. Chất lượng chưa có vẫn là “—”, không tự nâng%.
6. Panel AI nhận tier và HIGH hold backend. Timer có thể hiển thị tiến độ chờ nhưng không tự báo đã gửi/đã đủ hai kết quả. Probability47% không hiện Căng thẳng vừa dưới policy mới.
7. Điện thoại: poll tuần tự có timeout/abort/scope; đổi thiết bị xóa snapshot cũ, bỏ fallbackESP32-001. UNKNOWN/CALIBRATING/stale không hiện Bình thường. Giữ cảnh báo chưa xác nhận có mốc thời gian dù sensor ngắt.
8. “Khoảng thời gian” thẻ AI = cửa sổ model của inference đang hiển thị, quy đổi clock đúng; khoảng đợt cảnh báo thuộc bảng riêng. F5 không đổi cửa sổ lịch sử.
9. Giữ bố cục/font/7 mốc chart hiện có; timer tái render phần chữ cần thiết, memo chart không có mẫu mới. Không thêm banner/khung dư.

File: `PredictionPanel.tsx`, `StateCard.tsx`, `telemetryStream.ts`, `heartRateDisplay.ts`, `useLiveTelemetry.ts`, `Dashboard.tsx`, `TeacherMobile.tsx`, API/types và tests DOM/hook.

Nghiệm thu: cùng trace ESP/BE/FE cùng trạng thái; DOM kiểm tất cả chuyển tiếp mục6; keyboard/focus và reduced-motion giữ; browser visual/paint ghi bằng chứng khi công cụ khả dụng.

### P4 — Báo cáo nhất quán với kết quả đã lưu

1. Index lưu tier/policy/measurement, ID inference thật, raw probability riêng. Bỏ tự chia0,90 thành Vừa/Cao trong bảng.
2. Không gộp episode qua reset/đổi người/grace hết hạn/stale, dù boot/session vẫn giống nhau. Giữ record_count khác inference_count.
3. Gói held/grace được lưu nhưng đánh dấu; không tính như inference mới hoặc kết luận đã có dữ liệu đo liên tục.
4. Khoảng model lấy metadata; bảng dùng thời điểm nhận và khoảng episode có ghi rõ đơn vị. Query phải đúng scope, không lấy gói nhận sau sự kiện để lấp trước.
5. History chứa snapshot quan sát không được gọi là tái tạo chính xác feature; thêm provenance/digest của đầu vào model khi đã có cơ chế tương ứng, không bịa dữ liệu thiếu.
6. Không dựng lý do stress từ probability. Chỉ hiện mã lý do kỹ thuật đã có hoặc “—”; giải thích model là hạng mục riêng cần bằng chứng.
7. Lịch sử cũ thiếu tier/measurement: giữ nhãn legacy/chưa rõ, không sửa lại mức theo policy mới. Bổ sung pagination/indices có test.

File: `report_index.py`, `ai_report_service.py`, event/DB/migration, `api/reports.ts`, `reportHistory.ts`, `AiReports.tsx`.

### P5 — Người đeo, lượt thu, nhãn và hiệu năng biểu mẫu

1. Dùng khung Đối tượng hiện có cho đổi người; mã tự chọn/nhập như đã chốt, không épREAL_P04. Phân biệt gán nhãn lịch sử và đổi người đang đeo, không reset ESP khi sửa nhãn cũ.
2. Đổi người trực tiếp: đóng đoạn thu cũ → ghi boundary/subject mới → reset trạng thái phụ thuộc người có ACK → bắt đầu đo mới. Xử lý partial failure/retry bằng operation ID, không gán mẫu chuyển tiếp vào người mới khi reset chưa xong.
3. Modal theo key captureId; đổi lượt xóa nhãn/context/savedResult/pending state đúng phạm vi; không xóa nội dung đang nhập mỗi poll cùng lượt. Phản hồi save cũ không được hiện thành lượt mới đã lưu.
4. Không defaultlabel; người cũ giữ đúng mã, mã gợi ý không tự xác nhận danh tính. “Bỏ qua” giữ PENDING_REVIEW để xem lại.
5. Nối annotation intervals/revision vào UI hiện có: chọn khoảng, nhãn/ngữ cảnh, nguồn quan sát/lý do sửa; optimistic concurrency. Không đưa cửa sổ trộn nhãn/chuyển người vào train.
6. Capture giữ GSR/IMU khi HR thiếu, lưu quality/age/grace/measurement. Không tự tách mất mọi kênh theo một lần HR yếu.
7. Tải detail một lần theo captureId/revision; không kéo7200 mẫu mỗi3s. Poll metadata ngắn, không chồng request; summary theo revision/cache và truy vấn tổng hợp phù hợp.
8. Export/import giữ hash, original snapshots, subject/measurement/annotation lineage. Dataset khóa hiện có không tự cập nhật. Không auto-train/deploy khi lưu nhãn.

File: `capture_runs.py`, `capture_bundle.py`, dataset API/schemas, `useDatasetCapture.ts`, `DataLabelModal.tsx`, capture API và tests nhiều client/lượt.

### P6 — Hoàn thiện raw từ thiết bị và khả năng đối chiếu

1. Giữ HTTP raw tách MQTT live. Dùng đúng profile thực đọc từ board config, nguồnDEVICE; không dùng số mẫu/nhãn simulator.
2. Bổ sung hook mẫu FIFO thật RED/IR, IMU6 trục, GSR ADC tại điểm đọc thành công. Timestamp/sequence trước lọc; định nghĩa đơn vị theo hợp đồng, không tráo m/s² với g. RR thật có provenance riêng nếu bổ sung schema.
3. Bộ gom batch theo epoch phiên, static/bounded buffers, workerHTTP riêng. Chốt batch size/queue bằng đo peak heap và payload≤65536B; không mặc định board có PSRAM khả dụng. Không đợiHTTP trong sensing.
4. Retry cùng ID/hash, giới hạn queue/backoff/timeout. Hết queue ghi dropped ranges/counts, không âm thầm xóa hoặc coi đủ. Control/live ưu tiên, không thay ACL/auth bằng permissive mode.
5. START đặt epoch đúng một lần; STOP chốt cutoff/counts, drain/reconcile theo contract. Chỉ bật raw_recording_enabled khi thực sự đang ghi; recording_complete chỉ đúng sau đối chiếu đầy đủ.
6. Kiểm crash file/DB/fsync/dedupe; raw đầy đủ và snapshot nhãn phải truy được về cùng phiên/người/khoảng thời gian mà không thay dữ liệu lịch sử.
7. Thu thêm dữ liệu chỉ để kiểm transport khi có board; không yêu cầu dataset người mới để hoàn thiện phần mềm. Không dùng sóng giả gắnDEVICE để gọi nghiệm thu thật.

File: firmware communication/raw modules và sensor hooks, `raw_batch.py`, `raw_storage.py`, raw/session/control API, capture lineage, contract/examples và integration tests.

### P7 — Dọn mã, tối ưu tải và đóng gói

1. Lập caller map trước xóa; chỉ xóa runtime cũ sau khi caller mới và regression đã thay. Giữ adapter dữ liệu cũ, rollback model36 có tên profile rõ và frozen artifacts.
2. Dọn countdown/high-hold/report tier trùng trên FE; không để ba bộ policy chạy độc lập. Hằng số/fixtures có nguồn thống nhất và parity cross-language.
3. Đo CPU/copy/task stack, giảm tính toán thừa ở shared profile. Không bỏ quality/IMU hỗ trợ HR chỉ để giảm RAM.
4. Đo DB contention, event loop lag, queue, WS client chậm; giữ ownership/ordering/commit trước broadcast. Thêm metrics rơi/lỗi/readiness, không log secret/sóng người lên Git.
5. Chốt retention/archive có bảo vệ capture đã gán nhãn và backup/restore; không tự xóa raw/nghiên cứu trong cleanup.
6. Cập nhật runbook máy Trung/Tân, source/binary/model/policy/schema manifests và luồng vận hành thật. Ghi rõ thiếu hardware/browser/CI ở đúng mốc.

### P8 — Nghiệm thu toàn hệ thống

Chạy theo thứ tự: unit/state-machine → serializer/schema/TS → native replay/parity → BE/FE full → firmware profiles → broker/backend restart/DB fault → ESP trên bàn → đeo khi Trung có mặt → soak → fresh clone/CI commit cuối. Không chạy firmware đo cổ tay khi không có người xác nhận đã đặt.

## 6. Ma trận hồi quy bắt buộc

| Mã | Tình huống | Kết quả bắt buộc |
|---|---|---|
| L01 | Mở web, ESP chưa đeo; GSR/IMU vẫn có số | Chờ đo, không probability/normal giả |
| L02 | Tiếp xúc ổn, bắt đầu60s | Countdown tiến đúng timestamp, chưa dự đoán sớm |
| L03 | Warmup ở giây1/30/59, hở<5,2s rồi phục hồi | Pause/resume, không nhảy60 hoặc0 sai |
| L04 | Hở đúng5200ms/5201ms, phục hồi ngay sau hạn | Xóa lần cũ trước recovery; measurement mới,60s mới |
| L05 | Đủ60s nhưng chưa từng có HR hợp lệ | Chờ tín hiệu, không “0s” vô hạn hoặc đoán từ bàn |
| L06 | NORMAL↔MODERATE↔HIGH ở giây59/60/61 | Không khởi tạo lại60s hoặc grace5s |
| L07 | READY mất tiếp xúc | Chỉ grace5→1, giữ có đánh dấu, hết hạn UNKNOWN |
| L08 | Có tiếp xúc, HR ngắt3/15/>15s | Tuổi thật, missing đúng; forecast/AI allowance không lẫn |
| L09 | Hết grace đồng thời gói/snapshot cũ còn chờ | Không sống lại kết quả lần đo cũ |
| L10 | Reset khi warmup/normal/high/grace, ACK trùng/muộn/mất | Một lần tác dụng, measurement đúng, UI không metadata cũ |
| L11 | Disconnect/Connect/F5 cùng người | Không tự reset cảm biến/model; khôi phục vòng đời thật |
| L12 | Tháo đủ hạn khi browser ngắt rồi Connect | Không đưa prediction trước tháo trở lại |
| L13 | Tab sleep, clock hệ thống đổi, WS stale | Countdown không chạy ngược; không dự đoán bằng timer |
| T01 | Biên64,999/65/65,001;79,999/80;85/85,001;89,999/90 | C++/BE/FE cùng bảng2.2, cùng precision |
| T02 | Cao92% t0, giữ telemetry seq cũ đến t15 | Không tạo cảnh báo chỉ từ gói lặp |
| T03 | Cao92% t0 →87% t10, ID mới | Một cảnh báo ngay sau xác nhận thứ hai, không thêm10s |
| T04 | Cao92% →85% hoặc65% | Hủy hold, hạ đúng mức |
| T05 | Cao→grace→phục hồi nhanh | Giữ AI window nhưng hủy pending hold; chờ inference mới |
| T06 | Cao→UNKNOWN hoặc mất mạng | Không student_calmed; cảnh báo cũ chưa ACK còn |
| T07 | Hai HIGH thuộc boot/measurement/policy khác | Không ghép đủ10s |
| T08 | Thiếu một inference/sequence nhảy qua khoảng không biết | Không khẳng định liên tục, không bù bằng replay |
| T09 | HIGH episode, ACK/snooze/cooldown/restart | Không gửi trùng; trạng thái gửi/tiếp nhận đúng |
| F01 | Teacher A→B, phản hồi A đến muộn | Không hiện/chuông cảnh báo A dưới tên B |
| F02 | Teacher API timeout/401/registry rỗng | Stale/đăng nhập lại/không thiết bị, không ESP32-001 giả |
| F03 | Lịch sử model0,44 nhưng alert tierNONE | Không tự ghi Mức vừa |
| F04 | Probability86% đang HIGH theo hysteresis | Báo cáo và Dashboard cùng HIGH |
| F05 | Reload khi episode kéo dài hoặc đang grace | Khoảng model/episode không bị cắt theo tab |
| D01 | Modal lượtA chọnStress, đổi sangB | B chưa có nhãn; save A không cập nhật B |
| D02 | Poll cùng capture khi người dùng nhập | Không xóa form hoặc tải lại toàn bộ mẫu vô ích |
| D03 | Đổi người nhanh<30s, reset ACK lỗi/retry | Không mang prior/mẫu/người trước sang người mới |
| D04 | Annotation intervals, revision xung đột, import/export | Giữ gốc, không trộn nhãn/window hoặc mất mã người |
| R01 | Raw thật, retry/cắt mạng/queue đầy/STOP | Hash/count/cutoff/drop đúng, không block sensing |
| R02 | Kill giữa file/DB, backup/restore | Không ACK bền giả, tái thử không nhân dữ liệu |
| E01 | Nhiều device, client WS chậm, DB busy | Scope/ordering đúng, có số đo độ trễ/queue |
| E02 | Soak ESP≥2h | Ghi mọi gap/reboot/rate/heap; giữ tiêu chí gap≤5s đã có, FAIL vẫn ghi FAIL |

## 7. Đo hiệu năng và điều kiện dừng

- Model/feature parity giữ class decision và sai số trong tolerance đã khóa. Policy mới có tests riêng, không được gọi là model accuracy tốt hơn chỉ vì bớt báo.
- Sensing mục tiêu PPG/IMU50Hz, GSR20Hz theo profile hiện tại: dùng chênh counter/thời gian thật, báo gap/drop, không lấy hằng số làm số đo.
- Kiểm trên cùng trace: thời gian HR xuất hiện/bắt lại, coverage, false HR và Kalman lag; không đổi thuật toán nếu không có bằng chứng cải thiện. Không có reference đồng thời thì không công bố MAE người thật.
- Budget đề xuất giữ từ hardening: FE receive→paint p95≤100ms, queue hữu hạn, không event-loop DB wait; đo lại baseline trước/sau cùng tải. Thời gian model update là wall time nếu task bị ngắt, không gọi CPU thuần.
- Raw phải có memory headroom và sensing/live không hồi quy; vượt ngân sách thì giảm batch/queue theo số đo, không tắt ghi drop để che thiếu.
- Các ngưỡng thời gian/tier do Trung chốt không bị nới để test xanh. Không tăng thời gian chờ hiệu chuẩn hoặc thêm gating chất lượng để giảm báo giả.
- Kết thúc phần mềm khi toàn bộ P0–P7 có code/test/docs và P8 có bằng chứng tương ứng. Phần hardware/đeo/browser/Telegram thật/CI chưa chạy phải ghi NOT_RUN hoặc FAIL, không đổi thành hoàn tất100%.

## 8. Quản lý commit, tài liệu và bàn giao

- Giữ nhánh hiện tại và thay đổi cũ an toàn; không tạo nhánh từ dev cũ rồi mất phụ thuộc shared32. Khi chia PR/worktree phải dựa commit baseline đã chứa phụ thuộc và có manifest.
- Commit theo phần review được: (1) contract/tests; (2) lifecycle/policy firmware và consumers tương thích; (3) alert continuity; (4) FE/report; (5) capture/annotation; (6) raw transport; (7) cleanup/verification/docs. Không đẩy một producer mới mà consumer còn từ chối.
- Chỉ PR vào dev, giữ6 tên check CI; không force push/dev/main, không sửa test expected để hợp thức hóa lỗi. Merge chỉ theo ủy quyền/phạm vi hợp lệ và sau checks thật.
- Nhật ký mỗi phần: file/hàm, bug tái hiện, thay đổi, giữ/bỏ, lệnh/kết quả, chưa thử và bước tiếp. Phân biệt local modification/commit/deployed binary.
- Bàn giao gồm phiên bản firmware/model/feature/policy/schema; cách chạy/flash/reset/đổi người/gán nhãn; ma trận PASS/FAIL/NOT_RUN; giới hạn và rollback.
- Các tài liệu cũ có mô tả sáu topic/schema1.1/auto-connect/mốc kiểm cũ chỉ cập nhật nơi còn là hướng dẫn hiện hành; bằng chứng lịch sử giữ nguyên, thêm liên kết thay vì làm như các bản cũ đã có logic mới.

## 9. Tiếp tục sau compact

Đọc tài liệu này và nhật ký trước, kiểm git status thực tế. Không chạy lại train/notebook frozen hoặc đo người chỉ vì mất context. Tiếp tục từ checkpoint chưa xong, giữ policy ngưỡng mục2.2 và điều kiện hai inference10s mục2.3. Không dừng ở việc sửa riêng một timer rồi gọi hoàn thiện hệ thống.
