# Notebook 13 — Bản cuối dùng toàn bộ dữ liệu hiện có

Ngày thực hiện: **02/12/2026**. Trung xác nhận tiếp tục bằng dữ liệu đang có; chưa yêu cầu tổ chức đợt thu mới. **Yêu cầu cập nhật:** khi thu bổ sung, người dùng tự chọn/nhập mã trong khung gán nhãn hiện có; không bắt buộc bắt đầu từ REAL_P04. Cùng một người giữ mã cũ, người khác dùng mã riêng.

**Đã hoàn tất huấn luyện bản cuối và export bộ suy luận C++ riêng.** Model mới: `shared_stress_all15_wesad_refit_v1`. Chưa thay model hoặc nạp firmware lên ESP trong bước này.

## 1. Dữ liệu đã dùng

| Nguồn | Mã người | Cửa sổ |
|---|---:|---:|
| WESAD | 15 | 3.107 |
| REAL_P01–P03 | 3 | 707 |
| THCS001–012 | 12 | 40 |
| **Tổng** | **30 mã người** | **3.854** |

Có 2.776 cửa sổ không stress và 1.078 cửa sổ stress. Giữ toàn bộ các cửa sổ đã chuẩn hóa, đoạn ngắn/thiếu, nhãn011 đã được Trung sửa và thứ tự feature đã khóa. Không nhân bản cửa sổ hoặc dựng thêm số đo. Nhiều cửa sổ của cùng người/lượt có chồng lấn, không phải các người hay quan sát độc lập mới.

Đầu vào là projection snapshot1Hz chung đã chuẩn bị trước, không đưa trực tiếp ADC và µS vào cùng một cột theo tên. Chỉ số GSR tương đối vẫn có giới hạn chuyển miền như các bước trước; full refit không tự biến nó thành phép hiệu chuẩn vật lý.

## 2. Khác gì với chia train/validation/test?

**Giai đoạn chọn và đánh giá:** notebook07–12 đã dùng bộ chia theo người/phiên, chọn cấu hình/ngưỡng và lưu kết quả đánh giá lịch sử. Các file chia tập và kết quả đó giữ nguyên.

**Giai đoạn fit bản cuối:** sau khi khóa lựa chọn, notebook13 fit một artifact mới bằng cả 2.441 dòng train +740 validation +673 test lịch sử. Cấu hình/ngưỡng không tìm lại bằng dữ liệu test. Việc này dùng hết dữ liệu hiện có cho bản chuẩn bị tích hợp, thay vì giữ một phần chỉ để chọn model đã chốt.

Do bản mới đã học cả test lịch sử, **không còn tập test độc lập cho chính artifact mới trong dữ liệu đang có**. Không in accuracy/F1 trên tập fit để coi đó là độ chính xác ngoài thực tế, và không gắn điểm test của artifact cũ cho artifact mới. Đây là sự phân biệt giữa đánh giá phương án và fit bản cuối, không phải chia lại dữ liệu hoặc che việc dùng test để học.

Không cần thu thêm để hoàn thành bước fit/export hiện tại. Kiểm chứng trên người mới có thể làm sau với mã được chọn trong khung gán nhãn; đó là phép đo chất lượng ngoài dữ liệu đã học, không phải điều kiện chặn công việc tích hợp tiếp theo.

## 3. Cấu hình đã chốt

- **Extra Trees:**64 cây, độ sâu tối đa5, tối thiểu10 dòng/lá, seed20261202.
- **32 feature** theo đúng `shared-stress-1hz-v1`.
- Imputer học median từ toàn bộ tập fit cuối; không gán HR75 để giả số đo.
- Imputer thêm **7 cờ thiếu dữ liệu**, nên bên trong model có39 giá trị. Đây không phải39 chỉ số cảm biến mới; đầu vào caller vẫn32 feature.
- Trọng số người/lớp theo công thức đã dùng ở bước chọn model. Không dùng mã người, chẩn đoán hoặc giới tính làm feature.
- Xác suất raw, **ngưỡng0,44** giữ nguyên từ lựa chọn đã khóa; không fit thêm calibration hoặc tìm lại ngưỡng sau khi gộp dữ liệu.
- Suy luận Python dùng1luồng để giảm overhead, không thêm tầng lọc hoặc cổng chặn vào luồng đo.

Model SHA256: `41ac57b18d37b5c2fbc7015604650b34167f8da2b530e5e13f26fea47d87cb90`.

Trạng thái: **`ALL_CURRENT_DATA_FITTED_NOT_DEPLOYED`**. Model đang chạy trên hệ thống vẫn là `wesad_v1_plus_real_p01_hybrid30_70`.

## 4. Export và kiểm tính toán

[Notebook13](../../ai/notebooks/13-final-all-data-refit-and-export.ipynb) đã chạy đủ **6 code cell**, lưu output sau từng cell. Native evaluator được compile thật bằng g++15.2.0/C++17 trên laptop.

| Phép kiểm | Kết quả |
|---|---:|
| Vector lịch sử so Python–C++ | 3.854 |
| Probe số học tổng hợp/trống | 513 |
| Tổng vector | **4.367** |
| Khác quyết định lớp tại ngưỡng đã khóa | **0** |
| Sai số xác suất lớn nhất | **1,08×10⁻¹⁵** |
| Kiểm hai phía/đúng điểm cắt float32 | **4.137 đạt** |
| Số node/cây | 2.822/64 |
| Bảng readonly theo compiler host | **68.140 byte ≈66,54KiB** |
| C++ host trung bình | **1,18µs/vector**,100.000 lần |
| Python median/p95 | **5,68/7,34ms**,200 lần |

Đây là kiểm **cùng vector phải ra cùng phép tính**; không phải4.367 trường hợp kiểm chứng stress ngoài thực tế. Probe tổng hợp không được đưa vào fit. Các số tốc độ/tài nguyên trên là số đo host, chưa phải độ trễ hoặc peakRAM trên ESP.

## 5. File và cách chạy lại

| File | Vai trò |
|---|---|
| [final_refit.py](../../ai/src/models/final_refit.py) | Kiểm nguồn/lựa chọn, fit toàn bộ một lần, khóa artifact và export riêng |
| [notebook13](../../ai/notebooks/13-final-all-data-refit-and-export.ipynb) | Kiểm kê, huấn luyện, so Python–C++ và bàn giao có output |
| [test_final_refit.py](../../ai/tests/test_final_refit.py) |8test về schema/nhãn, median, ngưỡng cố định, cache và bảo vệ file |
| [audit_final_refit.py](../../scripts/audit_final_refit.py) | Kiểm hash, đủ dòng fit, median, trọng số các cây, parity và lịch sử không đổi |

Artifact local bị Git bỏ qua ở `ai/models/shared-stress-study-final-refit-v1/`:

- `plan.json`, `recipe/`: công thức, nguồn, quyết định và thư viện đã đóng băng.
- `model.joblib`, `refit_report.json`, `refit.lock.json`: model và hash khóa.
- `native/candidate_forest.h`, `native/parity_main.cpp`: evaluator C++ độc lập, chưa đặt vào production.
- `numeric-parity.json`, `handoff.json`, `audit.json`: kiểm số học, điểm nối và kết quả kiểm toàn vẹn.

```powershell
.\.venv\Scripts\python.exe scripts/run_notebook_cells.py ai/notebooks/13-final-all-data-refit-and-export.ipynb
.\.venv\Scripts\python.exe scripts/audit_final_refit.py
Push-Location ai
..\.venv\Scripts\python.exe -m pytest -q tests/test_final_refit.py
Pop-Location
```

Tái chạy dùng artifact đã kiểm hash; không fit lại hoặc ghi đè model đã khóa. Thay công thức/nguồn cần một run phiên bản khác. Không chạy lại notebook01–06 để ghi đè model production.

**Đã kiểm:**106test ML mục tiêu đạt; audit notebook13 PASS; notebook07–13 có tổng139codecell đã chạy;45file nguồn/split/model lịch sử/processing/production giữ nguyên hash. Chưa push, xác nhận CI remote, nạp firmware hoặc tuyên bố độ chính xác độc lập cho bản refit.

## 6. Bước tiếp theo

**Nối bộ tính32feature vào pipeline C++ và kiểm raw/snapshot→feature→model đầy đủ.** Firmware hiện tại dùng bộ36feature, nên không chép riêng header trọng số32feature vào bộ tính36feature. Cần giữ cùng công thức GSR, timestamp, cửa sổ và cách biểu diễn missing; sau đó build firmware, kiểm tài nguyên và quyết định tích hợp.

HR/Kalman, biểu đồ, luồng MQTT→backend→WebSocket→frontend tiếp tục giữ cách hoạt động hiện tại. Đợt thu mới hoặc mở rộng số người không còn nằm trước bước tích hợp này. Khi thu sau, tự chọn/nhập mã người bằng khung hiện có, giữ một mã/người qua các lần đo, không dùng kết quả AI để tự tạo nhãn.

Thông tin REAL_P04 trong plan/recipe/notebook13 đã khóa là ghi chú lịch sử trước khi Trung sửa yêu cầu, không phải điều kiện kiểm tra của giao diện hoặc API. Không sửa artifact huấn luyện để thay một quy tắc nhập liệu không tác động trọng số model.
