# Bộ feature chung — ứng viên offline

Ngày thực hiện: **02/12/2026**. Tiếp nối [kiểm công thức production](11-FEATURE-PIPELINE-PARITY.md), trước bước chia tập theo người/phiên.

**Đã tạo dữ liệu ứng viên, chưa train, chưa thay model hoặc nạp ESP.** HR, Kalman, ngưỡng cảnh báo và đường truyền đang chạy giữ nguyên. Bộ này có công thức mới được ghi riêng; không đưa thẳng vào model 36 feature hiện tại.

## 1. Kết quả thực tế

Thư mục local, được Git bỏ qua:

```text
ai/data/processed/shared-stress/shared-stress-1hz-v1/
```

| Nguồn | Không stress | Stress | Tổng cửa sổ |
|---|---:|---:|---:|
| WESAD, 15 mã người | 2.180 | 927 | 3.107 |
| REAL_P01/P02/P03 cũ, 3 mã | 557 | 150 | 707 |
| THCS001–012, 12 mã | 39 | 1 | 40 |
| **Tổng** | **2.776** | **1.078** | **3.854** |

Đây là **cửa sổ chồng lấn**, không phải 3.854 người hoặc ví dụ độc lập. Tên REAL đã bao gồm P01/P02/P03, không thêm P01 lần nữa. Chưa xác minh danh tính trùng giữa nhóm REAL và THCS.

- Giữ **14 cửa sổ ngắn**, **288 cửa sổ có giây hoàn toàn thiếu dữ liệu**, **5 cửa sổ có ít nhất một feature trống**. Các nhóm này có thể giao nhau.
- Giữ đủ **49 lượt/8.971 snapshot thiết bị**, gồm **727 snapshot THCS**. Không tạo thêm raw PPG/IMU giả.
- THCS011 vẫn là label=1, một cửa sổ **59 giây**, 59 bin GSR/ACC và 58 bin HR có giá trị. Không loại lượt này vì thiếu một giây so với cửa sổ chuẩn.
- Số cửa sổ khác CSV cũ vì dùng timestamp, giữ đuôi và đoạn ngắn, không mặc định 60 snapshot là 60 giây hoặc áp dụng lại các điều kiện loại cũ.

## 2. Đưa các nguồn về chung như thế nào?

### Thời gian và dữ liệu thiếu

Dùng **bin quan sát 1 giây**, lấy trung vị giá trị hữu hạn trong khoảng `[t−1s,t)`. Chỉ tính khi khoảng đó đã kết thúc. WESAD có nhiều mẫu thật trong mỗi bin; thiết bị cũ thường chỉ có một snapshot. Đầu ra 1 Hz không có nghĩa cảm biến gốc chỉ lấy một mẫu mỗi giây.

HR WESAD được tính từ BVP bằng MSPTD nhân quả đã lưu ở bước trước. `time_ms` là thời điểm kết quả có thể dùng; không đẩy nó lùi về đầu cửa sổ tính HR. Không đọc ECG, sai số dự đoán hoặc nhãn từ file so sánh để làm feature. HR có cửa sổ hỗ trợ 10 giây đi qua ranh giới điều kiện thí nghiệm được để trống trong cửa sổ có nhãn; giá trị gốc vẫn nằm trong bảng quan sát.

Cửa sổ mục tiêu **60 giây**, bước **10 giây**, thêm một cửa sổ đuôi khi cần. Giữ đoạn ngắn và gắn cờ. Không đi qua người/phiên/lượt thu/điều kiện WESAD. Các biên nằm trên lưới giây; metadata giữ thêm khoảng timestamp gốc và gap thật của snapshot.

Không nội suy, không forward-fill, không điền 75 bpm, không fit scaler/imputer. CSV trống tương ứng JSON null. Slope dùng khoảng thời gian thật giữa các bin; hiệu liên tiếp không nối qua giây mất dữ liệu.

### GSR: công thức chung chưa phải hiệu chuẩn vật lý

Grove trả ADC chưa hiệu chuẩn, WESAD trả điện dẫn µS. Không thể coi hai số này cùng đơn vị. Ứng viên chỉ thử một **chỉ số thay đổi tương đối không đơn vị**:

```text
baseline = trung vị 5 bin GSR dương đầu tiên đã quan sát
gsr_change = |ln(GSR / baseline)|
```

Baseline chỉ dùng quá khứ, giữ cố định sau khởi tạo; không dùng label để tìm đoạn nghỉ. Dùng tiếp baseline giữa các lượt của cùng người/thiết bị/phiên; reset khi đổi nhóm đó hoặc quá 30 giây không có bin GSR hợp lệ. Phiên không có ID được tách theo lượt. Bốn bin đầu chưa đủ baseline để tính chỉ số; không sửa ngược chúng sau này.

ADC chạm hai biên 0/4095 được ghi là không dùng được, vẫn giữ số quan sát trong provenance. EDA µS không dương cũng để trống.

**Giới hạn:** lấy trị tuyệt đối mất thông tin chiều tăng/giảm; quan hệ phi tuyến ADC–điện dẫn, gain của Grove và vị trí điện cực vẫn khác WESAD. Đây là phép chuẩn hóa để **thử nghiệm**, không chứng minh khả năng chuyển model sang thiết bị. Không gọi nó là µS, SCR, xác suất hay phần trăm chất lượng. Không áp dụng phép này vào live hiện tại.

[Tài liệu Grove](https://wiki.seeedstudio.com/Grove-GSR_Sensor/) mô tả đầu ra analog và khả năng chỉnh độ nhạy. [Tài liệu Empatica](https://www.empatica.com/blog/decoding-wearable-sensor-signals-what-to-expect-from-your-e4-data/) mô tả EDA 4 Hz/µS và ACC 32 Hz. Công thức ứng viên ở trên là lựa chọn kỹ thuật của dự án, không phải công thức hiệu chuẩn do hai hãng xác nhận.

### Gia tốc và HR

- ACC giữ m/s², có trọng lực. Tính độ lớn từ ba trung vị trục cùng giây. Thiếu một trục thì độ lớn trống, không thay trục bằng 0.
- HR giữ bpm quan sát được, không thêm một bộ ngưỡng mới. Snapshot thiết bị không có đủ timestamp từng nhịp để phân biệt HR mới với cache; metadata ghi giới hạn này. WESAD dùng BVP/HR đã tính theo phương pháp trên, không lấy HR từ ECG làm đầu vào.
- RED/IR, RR và gyro không có đủ thông tin tương ứng giữa các nguồn nên chưa đưa vào ứng viên này. Chúng vẫn được giữ ở dữ liệu gốc khi có, không bỏ chức năng hiển thị/đo trên hệ thống.

## 3. Vì sao ứng viên có 32 feature?

Đây là **bộ thống kê mới riêng cho quan sát 1 Hz**, không phải đổi tên hoặc cắt 4 cột bất kỳ từ model cũ. Không giữ các tên SCR/tonic có thể khiến người dùng hiểu nhầm snapshot đã có thông tin sóng đa tần số đầy đủ.

| Nhóm | Số cột | Nội dung |
|---|---:|---|
| GSR tương đối | 14 | Mean/std/min/max/biên độ/slope, trung vị/tứ phân vị/IQR, trung bình bình phương, biến đổi giữa hai giây liền nhau và tỷ lệ bin có giá trị |
| Gia tốc | 9 | Mean/std/min/max/biên độ/trung bình bình phương của độ lớn; std riêng Ax/Ay/Az |
| HR | 9 | Số/tỷ lệ bin có HR; mean/std/min/max/biên độ/slope và biến đổi giữa hai giây liền nhau |

`energy` ở đây là **trung bình bình phương giá trị đã gom theo giây**, không phải phổ năng lượng sóng thô. Tỷ lệ có dữ liệu thể hiện độ phủ, không phải độ chính xác. Mã người/phiên, nguồn, giới tính, thông tin sức khỏe và label không thuộc 32 cột đầu vào.

Contract đầy đủ: [shared_stress_1hz_v1.json](../../ai/contracts/shared_stress_1hz_v1.json). Hash hiện tại:

```text
7365129c0e62e3675ac42f067afef104608daa159fe79a1b4cb488e837af6bda
```

Nếu ứng viên sau này được chọn, phải train/export và kiểm parity C++ cho chính phiên bản này trước khi triển khai. Không tái sử dụng trọng số của model cũ với 32 cột mới.

## 4. File bàn giao

| File | Vai trò |
|---|---|
| `dataset.csv` | 32 feature, nhãn và ID cửa sổ để nối metadata; cột trống vẫn trống |
| `observations.jsonl` | Bin từng giây, số quan sát nguồn, GSR gốc/tương đối và baseline-ready; gồm cả đoạn WESAD không dùng nhãn |
| `windows.jsonl` | Khoảng thời gian, độ phủ, gap, số giá trị thiếu, nhóm người/phiên và giới hạn nguồn cho từng cửa sổ |
| `segments.jsonl` | Các lượt/điều kiện có nhãn và biên gốc; kiểm cửa sổ không trộn nhãn |
| `contract.json`, hai file `.py` | Bản đóng băng công thức và recipe đã tạo dữ liệu |
| `manifest.json` | Hash nguồn/đầu ra/recipe, thống kê và trạng thái chưa train/chưa triển khai |

Code mới:

- [shared_projection.py](../../ai/src/feature_extraction/shared_projection.py): gom theo thời gian, baseline quá khứ và tính thống kê.
- [prepare_shared_features.py](../../scripts/prepare_shared_features.py): đọc đúng nguồn đã chỉnh nhãn, kiểm hash, tạo bộ riêng và manifest.
- [test_shared_projection.py](../../ai/tests/test_shared_projection.py): fixture tổng hợp kiểm thời gian, thiếu dữ liệu, ranh giới nhãn, không rò ECG và tái chạy.

Không ghi đè CSV/model/raw cũ. Chạy lại cùng nguồn/recipe sẽ kiểm bộ có sẵn. Nguồn hoặc recipe thay đổi thì yêu cầu thư mục đầu ra mới; không âm thầm ghi đè bằng chứng.

## 5. Chạy lại và kết quả kiểm

Tại root repo:

```powershell
.\.venv\Scripts\python.exe scripts/prepare_shared_features.py
.\.venv\Scripts\python.exe scripts/prepare_shared_features.py --verify-only
Push-Location ai
..\.venv\Scripts\python.exe -m pytest -q tests/test_shared_projection.py tests/test_edge_feature_parity.py tests/test_feature_extraction.py tests/test_dataset_annotations.py tests/test_rebuild_device_dataset.py
Pop-Location
```

**57 test đạt**: 12 test projection mới và 45 test parity/feature/annotation/rebuild hiện có. Đã chạy tạo thật và kiểm checksum đầu ra. Không chạy train, không flash, không đo thêm người thật hoặc xác nhận CI remote.

## 6. Bước tiếp theo — chia tập, chưa đánh giá model

**Cập nhật 02/12/2026:** đã thực hiện bước chia tập theo người/phiên: [giao thức và kết quả](13-GROUPED-TRAIN-VAL-TEST.md). Tập nguồn này vẫn đóng băng; manifest của bộ chia được lưu riêng. Chưa huấn luyện.

1. Khóa danh sách đầu vào đúng 32 cột theo contract; tách metadata khỏi ma trận model.
2. Chia theo **người và phiên**, giữ cửa sổ chồng lấn/cùng raw ở cùng tập; xử lý cả phiên chung nhiều người. Xác minh mối liên hệ giữa REAL và THCS trước khi gọi chúng là các người độc lập.
3. Báo cáo từng nguồn và nhãn. THCS chỉ có một người stress, chưa đủ để tự đánh giá độ tổng quát stress theo người; không chia ngẫu nhiên cửa sổ để tạo điểm đẹp.
4. Quy định riêng cách dùng cửa sổ ngắn/gap/thiếu cho thử nghiệm và kiểm độ nhạy. Giữ nguyên bộ gốc, không xóa các trường hợp khó. Fit scaler/imputer trên train sau khi chia.
5. Sau đó mới so baseline/ứng viên với model hiện tại, kiểm riêng ảnh hưởng chuyển miền GSR và mất độ phân giải do snapshot. Chưa có cơ sở khẳng định ứng viên mới chính xác hơn hoặc nhanh hơn.
