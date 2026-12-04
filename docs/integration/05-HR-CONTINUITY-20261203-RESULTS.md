# Đối chiếu độ liên tục HR — 03/12/2026

## Quyết định

**Giữ firmware 0.5.4-shared32-rr, không nạp ứng viên thử.** Chưa có ứng viên chứng minh đồng thời tốt hơn về khả năng có HR, độ trễ và nhận nhầm theo yêu cầu. Đây là kết quả của vòng kiểm tra, không phải tuyên bố HR cổ tay đã được tối ưu xong.

Đã thử trong bản sao riêng của code đang chạy; không lấy Git HEAD thay working tree. Không sửa model LR, bộ 32 feature, LED, tần số thu mẫu, ngưỡng AI, hiệu chuẩn hay thiết kế Dashboard. Raw và dữ liệu đối chiếu giữ local, không đưa vào Git.

## Vì sao có % nhưng chưa hiện BPM?

Hai giá trị trả lời hai câu hỏi khác nhau:

- % phản ánh thu mẫu và bằng chứng quang học/chất lượng của RR trong cửa sổ kỹ thuật. Nó có thể còn giá trị khi chưa có RR mới được bộ lọc chấp nhận.
- BPM cần qua nhận tiếp xúc, bộ tính RR, kiểm tra tuổi và bộ lọc ổn định. Mẫu quang mới không tự tạo ra một nhịp tim mới.

Log thật đã thấy mất HR ngay trên firmware trong khi vẫn thu được PPG. Vì vậy chưa có bằng chứng để quy lỗi này cho WebSocket hoặc FE. Không tăng % hay kéo dài nét xanh để che tình trạng thiếu bằng chứng.

Rà soát phát hiện hai vấn đề cụ thể:

1. Cuối `PpgBeatTracker::update()`, timestamp của HR được gia hạn theo từng mẫu PPG khi kết quả cũ còn valid. Trong kiểm tra sóng 75 BPM, 20 giây sau khởi động có 1.000 lần đổi timestamp; bản sửa theo RR chỉ có 26 lần. **26 là số cập nhật RR của bộ dò, không phải xác nhận y khoa rằng nhận đúng 26 nhịp.** Lỗi này làm khó phân biệt HR mới với HR còn giữ lại, đồng thời khiến Kalman nhận nhiều bản sao của cùng một RR như đầu vào mới.
2. `HrStabilityFilter` xóa cờ fresh ngay sau một poll không hợp lệ/candidate bị loại, dù kết quả được chấp nhận trước đó còn trong hạn 3 giây. Nếu poll sau dùng lại cùng timestamp, nhánh bỏ qua trùng chưa phục hồi cờ. Đã tái hiện bằng C++.

Chỉ sửa timestamp làm thay đổi nhịp cập nhật của cả chuỗi RR → Median/EMA → Kalman, nên không thể coi đó là một thay đổi hiển thị đơn giản. **Hai vấn đề trên chưa được sửa trong firmware đang nạp.**

## Cách đối chiếu

- Baseline: snapshot có hash của code tại đầu vòng này, không gồm `network_config.h` hay credential.
- C++ thực chạy RR → tiếp xúc → mô phỏng hạn driver 3 giây → Kalman → xuất 1 Hz, dùng chung timeline giữa các bản.
- 95 ca phát triển: 54 ca có sóng tổng hợp, 4 đối chứng không có nhịp, 27 recording thiết bị không có HR tham chiếu, 10 recording BIDMC.
- 83 ca kiểm tra: 42 ca sóng với seed/dải BPM khác, 4 đối chứng, 27 recording thiết bị khác và 10 recording BIDMC khác. Các lượt của cùng người có thể xuất hiện ở nhiều recording thiết bị; không diễn giải đây là kiểm định người mới.
- Sóng tổng hợp kiểm các mức 40–200 BPM, tín hiệu yếu, nhiễu, đổi mức, tăng dần và sụt tiếp xúc ngắn.
- BIDMC dùng PLETH đổi 125 → 50 Hz qua FIR, ánh xạ affine cố định vào IR. Tham chiếu là HR từ monitor ECG tại thời điểm xuất, không dùng PULSE từ PPG làm đáp án. Đây là tín hiệu công khai từ cảm biến ngón tay/bối cảnh bệnh viện, **không thay kiểm định MAX30102 ở cổ tay**. [Nguồn BIDMC 1.0.0](https://physionet.org/content/bidmc/1.0.0/).
- Bỏ 10 giây đầu khi tính tỷ lệ; xuất một lần mỗi giây. MAE được tính ở các thời điểm có kết quả còn mới theo RR; bảng dưới là trung bình MAE theo recording, không phải MAE gộp mọi mẫu.
- “Trong ±5 BPM” dùng mẫu số là toàn bộ thời điểm đủ tham chiếu, gồm cả lúc bộ dò không xuất HR; tránh chọn riêng các đoạn đẹp.
- “Còn mới theo RR” là tuổi của lần RR thực sự được thuật toán chấp nhận ≤3 giây. Không đồng nghĩa RR đó đúng sinh lý. Baseline được gắn thêm trường audit trong bản sao để nhận ra việc gia hạn timestamp.
- Replay không chạy I2C, MQTT hoặc FE, dùng motion=0 và AGC tắt theo cấu hình build hiện tại. Không dùng phép thử này để khẳng định đã xử lý nhiễu chuyển động bằng IMU hay đo độ trễ thực trên board.

## Ứng viên tổng hợp

Ứng viên `balanced` giữ cấu trúc bộ dò RR hiện có, sửa đồng hồ theo RR, thử Median 5 thay Median 8/EMA trùng tầng, cập nhật Kalman theo RR riêng biệt và phục hồi theo bằng chứng RR. Không tăng LED hoặc ép nhịp về dải nghỉ. Chọn ứng viên sau ca phát triển và lưu hash trước khi chạy bộ kiểm tra; không chọn lại tham số theo kết quả kiểm tra.

| Bộ kiểm tra | Bản đang chạy | Ứng viên |
|---|---:|---:|
| BIDMC: MAE theo recording | 3,83 BPM | 3,03 BPM |
| BIDMC: thời điểm có RR mới và trong ±5 BPM | 86,24% | 89,94% |
| Sóng tổng hợp có nhịp: MAE | 3,62 BPM | 3,64 BPM |
| Sóng tổng hợp có nhịp: thời điểm có RR mới và trong ±5 BPM | 92,78% | 95,32% |
| Recording thiết bị không tham chiếu: độ phủ HR mới theo RR | 39,08% | 34,20% |

Kết quả có tham chiếu có cải thiện ở một số tiêu chí, nhưng độ phủ trên recording thiết bị giảm. Không thể dùng bảng BIDMC để khẳng định đã đo cổ tay tốt hơn.

Đối chứng không có nhịp vẫn phát hiện hạn chế: nhiễu trắng/màu còn bị nhận thành HR; sóng chuyển động tuần hoàn vào một kênh IR bị nhận nhầm ở cả hai bản. Không giấu các ca này hoặc ghi toàn bộ kiểm tra chất lượng là PASS.

## Lượt cổ tay người dùng vừa xác nhận

Thu từ COM7 bằng firmware đang có, không reset/nạp bản mới. Dashboard vẫn dùng Wi-Fi/MQTT; USB chỉ lấy raw chẩn đoán cho phép so cùng đầu vào.

- File local: `backend/storage/local/ppg-20261203-184621-438a8e.csv`.
- 40,015 giây, 2.002 mẫu, khoảng cách lớn nhất 20 ms, không timestamp lùi/lặp, trace drop=0.
- SHA-256: `00f0e4c09a3d7e48125e363a5ef99aea58b726cee39b562c2a06fcbb0399c0dc`.
- Không có HR tham chiếu đồng thời, nên chỉ so hành vi xuất và tuổi bằng chứng; không chấm sai số BPM cổ tay.

| Sau 10 giây đầu, tại 30 mốc xuất | Bản đang chạy | Ứng viên |
|---|---:|---:|
| Có HR theo cờ xuất của firmware replay | 27/30 | 14/30 |
| Có HR còn trong hạn theo RR được chấp nhận | 13/30 | 14/30 |
| Bắt đầu có HR còn mới, tính từ đầu trace | 3 giây | 4 giây |

Một phần nét xanh ở baseline là giá trị được gia hạn timestamp, không phải RR mới. Tuy nhiên, chỉ chênh một mốc còn mới và bắt đầu chậm hơn một giây **chưa chứng minh ứng viên phù hợp hơn với yêu cầu cổ tay**. Không nạp bản này để người dùng gặp nhiều đoạn trống hơn rồi gọi là tối ưu.

## Bản sửa nhỏ chỉ giữ kết quả trong hạn gốc

Thử riêng `cache_only`: giữ mọi phép tính BPM, tham số và lịch sử chấp nhận như baseline; chỉ giữ cờ fresh trong hạn gốc 3 giây khi poll/candidate kế tiếp lỗi. Không kéo dài timestamp và không xuất khi mất tiếp xúc.

- Kiểm 178 ca: lịch sử BPM/timestamp được bộ lọc chấp nhận không đổi, BPM ở các mốc cả hai bản cùng xuất giống hệt nhau.
- Lượt cổ tay mới: cả hai cùng xuất 27/30 mốc, cùng có 13/30 mốc còn mới theo RR. Không cải thiện lượt này.
- Đối chứng nhiễu màu của ca phát triển: thời gian xuất HR nhầm tăng từ 91,67% lên 93,33%. Việc giữ nguyên lịch sử chấp nhận không đủ: giữ kết quả sai lâu hơn vẫn làm tăng thời gian hiển thị sai.

**Không áp dụng bản sửa nhỏ.** Nó sửa được một hành vi cache đã tái hiện, nhưng chưa qua điều kiện không tăng nhận nhầm.

## Kiểm tra đã chạy và phần chưa đạt

| Kiểm tra | Kết quả |
|---|---|
| Thu raw 40 giây trên ESP hiện tại | Hoàn tất; không mất mẫu trace trong lượt này |
| So C++ các biến thể cùng timeline | Hoàn tất, gồm ca đạt và ca không đạt |
| Characterization timestamp, poll trùng/lỗi, hạn 3 giây, mất tiếp xúc, gap/reset | PASS cho hành vi được mô tả của từng bản sao |
| Bộ lọc hiện tại: phục hồi qua 9 mức HR tổng hợp | PASS; trường hợp chậm nhất 13 giây |
| FE lifecycle/telemetry/tuổi HR | 47/47 PASS |
| Không tăng nhận nhầm với bản chỉ giữ cache | FAIL ở đối chứng nhiễu màu |
| Cải thiện đồng đều trên cổ tay với bản tổng hợp | Chưa đủ bằng chứng; không áp dụng |
| Hash các file firmware trong snapshot | Không đổi |
| Build/nạp ứng viên, đo thời gian CPU trên board, so HR tham chiếu cổ tay | NOT_RUN; ứng viên chưa đủ điều kiện nạp |

Không có CI remote trong vòng này. Không coi kiểm thử phần mềm là nghiệm thu độ chính xác HR. Model và logic AI hiện tại được giữ nguyên; không đưa nhịp nét đứt vào AI.

## Tái hiện và lưu bằng chứng

Mã kiểm tra riêng:

- `scripts/benchmark_rr_continuity.py`: tạo bản sao, dựng ứng viên, chạy replay và ghi quyết định.
- `ai/edge_firmware/tests/native/rr_continuity_replay.cpp`: dùng bộ xử lý C++ thực để xuất kết quả và provenance RR.
- `ai/edge_firmware/tests/native/rr_continuity_characterization.cpp`: kiểm hành vi đồng hồ/cache; không đưa vào binary ESP.

Bằng chứng đã khóa ở `backend/storage/local/hr-continuity-v1-20261203/`: `baseline.json`, `input_manifest.json`, `selection.json`, `development.json`, `validation.json`, `current-wrist.json`, `current-wrist-recheck.json`, `cache-evaluation.json`, `decision.json`. Manifest giữ hash 95 file nguồn local và báo cáo gốc; không ghi đè bộ phát triển/kiểm tra đã dùng để chọn ứng viên.

Trên máy đang có các file local này:

```powershell
.\.venv\Scripts\python.exe scripts/benchmark_rr_continuity.py stage
.\.venv\Scripts\python.exe scripts/benchmark_rr_continuity.py verify
.\.venv\Scripts\python.exe scripts/benchmark_rr_continuity.py compare-cache
.\.venv\Scripts\python.exe scripts/benchmark_rr_continuity.py current
.\.venv\Scripts\python.exe scripts/benchmark_rr_continuity.py decision
node --test frontend/tests/lifecycle-v3.test.mjs frontend/tests/live-telemetry.test.mjs
.\.venv\Scripts\python.exe scripts/check_hr_filter_recovery.py
```

Clone mới không có raw/snapshot riêng này nên không tự tái hiện được các con số cổ tay. Không tự tải dữ liệu hay tạo dữ liệu giả thay cho file thiếu. `snapshot`, `development`, `validation` phục vụ vòng nghiên cứu mới và từ chối ghi đè bằng chứng cũ; muốn làm vòng khác phải chọn RUN riêng trong script và khóa đầu vào mới.

Bước kỹ thuật tiếp theo, nếu tiếp tục nghiên cứu, là hoàn thiện **toàn bộ** đường timestamp RR → lịch cập nhật bộ lọc → provenance telemetry để tách tuổi nhịp khỏi tuổi sample, rồi kiểm trên cùng raw và HR tham chiếu đồng thời. Không tiếp tục giảm ngưỡng, tăng % hoặc đổi nhiều tham số ngay trên ESP chỉ để có số liên tục.
