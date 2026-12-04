# Bước 3 — Đặc trưng Python và ESP

**Phạm vi phiên bản:** tài liệu này đối chiếu bộ36cột `edge-features-v1` lịch sử, gồm quy tắc HR1/0,25. Model hiện hành `shared_lr_all15_wesad_v2` dùng bộ32cột `shared-stress-1hz-v1`, giữ HR thiếu thay vì điền nhịp vàng. Không áp dụng phần trọng số bên dưới cho model hiện hành; xem [kết quả kiểm tra luồng đang chạy](../integration/POST_CALIBRATION_CAPTURE.md#nhịp-duy-trì12s-và-đối-chiếu-trọng-số-hr--2026-12-03).

Ngày kiểm chứng: **02/12/2026**. Thuộc quy trình ML mới: chốt nhãn → chốt nguồn → đồng nhất đặc trưng → chia tập → đánh giá → train. Không nhầm bước 3 này với bước chuyển đổi WESAD lịch sử hoặc nhóm 3 trong kế hoạch tích hợp thiết bị cũ.

## Kết quả

Đã chốt đặc tả `edge-features-v1`, viết bộ tham chiếu Python và kiểm với **hàm C++ production thật**. Công thức 36 cột khớp trong sai số số học đã quy định. Không huấn luyện, thay trọng số model, đổi thuật toán HR/Kalman, thay ngưỡng hoặc nạp ESP.

**Điều chưa được chứng minh:** các CSV WESAD/thiết bị lịch sử chưa phải cùng phiên bản đặc trưng production để nối train trực tiếp. Kiểm công thức đạt không có nghĩa dữ liệu snapshot 1 Hz đã tái hiện đủ pipeline đa tần số. Báo cáo máy đọc giữ `merge_training_ready=false` cùng nguyên nhân cụ thể; không sửa nhãn “đã chuẩn hóa” cho đẹp.

## 1. Phạm vi bước 1 và 2 đã chốt

- Bài toán nhị phân: không stress `0`, stress `1`. `stress_mild` của người 011 là nhãn `1` với ngữ cảnh nhẹ do người thu ghi nhận, chưa phải bài toán chia mức độ.
- Ba nguồn: WESAD; ba mã REAL_P01/P02/P03 cũ; 12 người THCS001–012. Không cộng P01 thêm một lần vào chính bộ REAL.
- Ghi chú ASD/giới tính ở metadata local, không dùng làm nhãn stress hoặc feature.
- Nguồn giữ nguyên hash; bộ đã sửa nhãn ở `ai/data/collected/imports/field-annotations-v1/` có cohort và manifest riêng. Chưa xác minh toàn bộ quan hệ danh tính giữa các đợt; chia người phải xử lý việc này ở bước 4.
- Riêng THCS: 727 snapshot, 13 lượt, 40 cửa sổ theo công thức cũ; chỉ 011 có stress. Không coi các cửa sổ chồng lấn là ví dụ độc lập hoặc số người stress lớn hơn một.

## 2. Đặc tả đang chạy trên ESP

Đặc tả đầy đủ và thứ tự 36 cột: [`ai/contracts/edge_features_v1.json`](../../ai/contracts/edge_features_v1.json). Tên phiên bản mô tả công thức hiện tại, không phải thuật toán được thay mới.

| Nhóm | Đầu vào extractor | Nhịp/bộ đệm danh định | Cách xử lý đang giữ |
|---|---|---|---|
| EDA: 14 cột | Chỉ số điện da tương đối sau mapper | 4 Hz / 240 slot | ADC deadband ±6; EMA; nền causal; tonic 20 slot, lặp biên; phasic dương; SCR cách ≥4 slot |
| ACC: 13 cột | Gia tốc sau EMA driver và chính sách xung va chạm, m/s² | 10 Hz / 600 slot | Norm dịch quanh tham chiếu; bốn cột trung bình cố định; std trục vẫn từ dữ liệu |
| HR: 9 cột | HR sau tracker/Kalman đang dùng | 1 Hz / 60 slot | HR40–200; tuổi mới ≤3s; mẫu thiếu điền theo chính sách cũ với trọng số0,25; giữ cờ valid |

Cửa sổ danh định60s, bước suy luận10 slot HR. Sampler lấy khi `update()` đủ khoảng thời gian, không bù mẫu bằng nội suy. Vì vậy 240/600/60 slot không tự chứng minh cửa sổ trải đúng60s nếu lịch task bị chậm. Nhịp chip/cảm biến gốc khác nhịp extractor AI; không đổi thông số phần cứng trong bước này.

**Bốn cột tham chiếu cố định trong extractor hiện tại:**

- `acc_norm_mean = 9.7492342`.
- `acc_x_mean = 2.5510299`.
- `acc_y_mean = -0.7888136`.
- `acc_z_mean = 1.5876733`.

Chúng là phép ghim miền đầu vào model, không phải số gia tốc trung bình thực đang hiển thị trên Dashboard. Giữ nguyên để không đổi hành vi model đang dùng; không dùng chúng làm kết luận vật lý. Nhánh REAL NoOrient32 đã có trọng số bốn cột này bằng0.

EDA ở đây là **chỉ số tương đối**, không được ghi là µS đã hiệu chuẩn. Nhánh ADC và nhánh conductance được hiệu chuẩn có phép ánh xạ khác nhau trong firmware; chưa chứng minh hai nhánh tương đương thống kê chỉ vì cùng đầu ra14 cột.

HR thiếu toàn bộ cửa sổ vẫn có giá trị điền theo resting HR causal, nhưng `hr_valid_ratio=0`, `hr_is_valid=0`. Giá trị điền không phải số đo mới. HR/ACC/EDA không bị siết điều kiện mới ở bước này.

## 3. Những khác biệt đã xác nhận

| Nội dung | WESAD `wesad-features-v1` | Capture cũ `capture-snapshot-legacy-v1` | ESP `edge-features-v1` |
|---|---|---|---|
| EDA đầu vào | EDA vật lý µS | ADC chiếu quanh nền, snapshot1Hz | Mapper stateful4Hz; có deadband, nền phụ thuộc trạng thái HR/policy |
| Tonic | Convolution `same` đệm0 | Trung bình đoạn5 mẫu, biên ngắn | 20 slot @4Hz, offsets−10…+9, lặp biên |
| SCR | Tìm đỉnh/distance theo SciPy | Đếm đỉnh1Hz | Quét trái→phải, khoảng4 slot, float32 |
| Gia tốc | 32Hz, trung bình đo thật | Khoảng1Hz, trung bình đo thật | 10Hz; norm/means ghim tham chiếu |
| HR duy trì | Không trọng số, fill10 slot | Không trọng số, fill15 slot | Mẫu hợp lệ trọng số1; điền0,25; min/max từ mẫu hợp lệ |
| HR fallback | Median HR toàn đoạn baseline người đó | Cố định75 nếu trống | Resting HR causal tại thời điểm chạy |
| Cửa sổ |60s theo trục dataset|60 mẫu, có thể dài91,803s|Bộ đệm danh định đa tần số |

CSV WESAD có **3.040 dòng/15 người** và tên36 cột khớp, nhưng cả3.040 dòng không có cùng bốn cột tham chiếu với production. Với715 cửa sổ thiết bị đã sửa nhãn, probe trên cùng giá trị phát hiện **20 cột** có ít nhất một chênh lệch đáng kể so với extractor capture cũ. Phần chênh lệch có cả tần số giả định khi tính slope/tonic; không diễn giải thành sai số dự đoán model.

`scripts/extract_wesad_features.py` hiện tính HR fallback từ toàn bộ đoạn baseline có nhãn của người đó. Phép này có thể lấy mẫu nằm sau cửa sổ đang xét; không coi đó là pipeline causal tương đương ESP. Giữ artifact lịch sử để đối chiếu, cần chuyển về nền causal/train-only phù hợp khi chuẩn bị ứng viên mới. Không dùng kết quả benchmark lịch sử làm bằng chứng bản mới đã đạt.

## 4. Code đã thêm

- `ai/src/feature_extraction/edge_features.py`: công thức Python độc lập cho36 feature và mapper EDA stateful; làm oracle, không fit tham số.
- `ai/src/feature_extraction/edge_pipeline.py`: build/chạy pipeline C++ thật từ Python và tính độc lập logit WESAD/hybrid theo artifact JSON. Phân biệt raw probability, calibrated probability và điểm sau policy.
- `ai/edge_firmware/tests/native/edge_feature_probe.cpp`: gọi trực tiếp extractor/mapper production trên buffer kiểm thử.
- `ai/edge_firmware/tests/native/pipeline_replay.cpp`: replay từ đầu ra driver với23 trường có cờ contact/calibration/tuổiHR/RR/PPG/gyro/impact; đây không phải bộ tính HR từ RED/IR.
- Hook `ASD_AI_REPLAY` chỉ tồn tại trong build native, không thêm buffer/probe vào firmware production.
- `ai/src/feature_extraction/feature_contract.py`: kiểm phiên bản công thức, hash contract, preprocessing và bằng chứng projection trước khi tạo ma trận train chung. Đây là kiểm tra offline; không chặn cảm biến hoặc live.
- `scripts/check_feature_pipeline.py`: báo cáo parity và khả năng tương thích nguồn. CI thêm bước này trong job hiện có, giữ nguyên sáu tên check bảo vệ nhánh.

Không đổi nội dung số đo/CSV lịch sử để ép khớp. Hai extractor cũ có tên phiên bản rõ và chú thích giới hạn, giữ công thức để tái hiện model cũ.

## 5. Kiểm chứng đã chạy

| Bài kiểm | Kết quả |
|---|---|
| pytest feature parity / feature cũ / annotation / rebuild | **45 test đạt** sau các thay đổi cuối |
| Native probe32 ca giả lập +715 buffer từ dữ liệu thật | PASS /36 cột; abs≤8e−4 + rel8e−5 |
| Sai lệch tuyệt đối lớn nhất probe32 ca | Khoảng1,56e−4; không phải sai số HR hoặc độ chính xác model |
| Sai lệch tuyệt đối lớn nhất probe715 buffer | Khoảng8,51e−5; không phải kiểm độ đúng sinh lý |
| Bộ đếm motion ở ngưỡng0,5; SCR ở ngưỡng/plateau | Khớp quyết định float32 C++; không nới tolerance để che lệch nguyên bộ đếm |
| Replay driver→feature→logit→hybrid→policy | Có calibration, cadence10s, NORMAL/ATTENTION, hở tiếp xúc, reset, giữ sequence; không đo người thật |
| Hồi quy HR/Kalman/impact/policy |13 native test + hybrid PASS |
| Export trọng số |512 vector,0 khác lớp, max logit error≈6,24e−6 |
| Header compatibility |PASS |
| PlatformIO `esp32s3_supermini` |BUILD PASS; RAM145.180B/Flash999.533B; chưa nạp ESP |

Khi build thật đã phát hiện enum `StressTier::HIGH` trùng macro Arduino `HIGH`. Đổi tên nội bộ thành `HIGH_STRESS`, giữ nguyên giá trị2, chuỗi wire `HIGH` và các ngưỡng. Stub native bổ sung macro HIGH/LOW để hồi quy bắt lỗi này. Đây là sửa build, không thay mức cảnh báo.

Đã đối chiếu với baseline đóng băng: hàm sample EDA/ACC/HR, bộ trích xuất36 feature, hai header trọng số và `hr_stability.h` giữ nguyên công thức/nội dung trọng số. Thay đổi C++ trong bước này là hook test, ghi chú và tên enum tránh macro.

Không có bằng chứng phần cứng, độ chính xác stress mới hoặc CI remote mới trong bước này. Thời gian `native_host_us` chỉ là thời gian trên CPU laptop, không phải latency ESP hay end-to-end.

## 6. Chạy lại

Tại root repo:

```powershell
.\.venv\Scripts\python.exe scripts/check_feature_pipeline.py --device-bundle ai/data/collected/imports/field-annotations-v1 --wesad-csv ai/data/processed/wesad/features-v1/dataset.csv --report backend/storage/local/feature-pipeline-audit-2026-12-02.json
```

Không cần dữ liệu người thật để kiểm công thức trên CI:

```powershell
.\.venv\Scripts\python.exe scripts/check_feature_pipeline.py --report backend/storage/local/feature-parity-fixture.json
Push-Location ai
..\.venv\Scripts\python.exe -m pytest -q tests/test_edge_feature_parity.py tests/test_feature_extraction.py tests/test_dataset_annotations.py tests/test_rebuild_device_dataset.py
Pop-Location
```

Cần g++/clang++; Windows có thể dùng g++ ở `C:/msys64/ucrt64/bin` hoặc đặt `CXX`. Không thay kiểm C++ bằng fixture Python tự viết nếu thiếu compiler.

Báo cáo local có hash contract, nguồn Python/C++, model và nguồn raw/CSV. Dữ liệu và báo cáo local bị Git bỏ qua. Không đưa tên người hoặc ghi chú sức khỏe vào feature/các fixture CI.

## 7. Điểm nối bước 4

**Cập nhật 02/12/2026:** đã tạo projection ứng viên riêng ở [bộ feature chung](12-SHARED-FEATURE-DATASET.md). 3.854 cửa sổ/32 feature dùng quan sát 1 Hz và giữ missing; không thay contract 36 feature production. Đây là bộ để thử nghiệm, chưa chứng minh chuyển miền GSR hoặc tương đương toàn pipeline ESP. Tiếp theo chia tập theo người/phiên.

**Đã xong trong bước 3:** khóa định nghĩa và kiểm chứng extractor production, tách rõ phiên bản cũ, xác định khác biệt/giới hạn dữ liệu và thêm kiểm tra tương thích offline.

**Chưa nhận bộ dữ liệu chung là sẵn sàng train:** trước khi fit/scaler ở bước tiếp theo, phải chọn projection ứng viên có phiên bản cho từng nguồn, dùng thông tin quan sát được và ghi rõ phần snapshot chỉ gần đúng. Không nội suy1Hz thành mẫu đo4/10Hz để giả có dữ liệu; không ghép µS với ADC/chỉ số tương đối như cùng đơn vị. Nếu dùng mô hình kết hợp nhiều nhánh, mỗi nhánh giữ extractor và kiểm thử tương ứng, hợp nhất điểm ở bước đánh giá thay vì nối CSV không tương thích.

Không thể phục hồi chính xác RED/IR/RR, tuổi từng nhịp, contact hoặc nền policy lịch sử từ file snapshot hiện có. Vẫn giữ các dữ liệu này để đánh giá/hiệu chỉnh gần đúng và kiểm báo nhầm; không xóa đoạn khó hay siết đường live để né giới hạn.
