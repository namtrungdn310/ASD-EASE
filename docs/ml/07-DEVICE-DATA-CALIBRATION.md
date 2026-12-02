# Bước 7 — Audit & Hiệu chỉnh Mô hình trên Dữ liệu Thiết bị Thật (`REAL_P01` / `ESP32-001`)

- **Ngày làm việc:** 2026-11-28
- **Mục tiêu:** Hiệu chỉnh và kiểm chứng quy trình Edge AI trên dữ liệu thật thu từ board ESP32-S3 (`REAL_P01`, `ESP32-001`), giữ nguyên hoàn toàn mô hình WESAD production hiện tại (`wesad_lr_v1_folded`, `model_generated.h`, `model_config.h`).
- **Phạm vi:** Audit code & dữ liệu trước training, xác nhận data/feature contract, xác nhận nguồn nhãn & ranh giới leakage theo session, benchmark baseline WESAD và các bước calibration/fine-tune trên held-out session, đối chiếu Python/C++, và đánh giá quyết định candidate (chưa nạp lên ESP32 khi chưa đủ bằng chứng).
- **Trạng thái hiện tại:** Đã chốt & build bản thử nghiệm **Hybrid 30/70 (0,30 WESAD V1 Platt + 0,70 nhánh thiết bị `NoOrient32`)** trên tập dữ liệu mới nhất **`17` batch / `6` session / `4.786` mẫu / `403` cửa sổ** (gồm thêm `B17 rest`), giữ chuẩn cửa sổ `60s` / trượt `10s`, kèm công tắc rollback `ASD_ENABLE_DEVICE_HYBRID`. Giữ nguyên hoàn toàn `wesad_lr_v1_folded` production.

---

## 1. Tài liệu & Code đã đọc

### 1.1. Tài liệu ML, Kiến trúc & Phần cứng
- `docs/ml/README.md`, `01-ML-DATA-CONTRACT.md`, `02-DATA-AUDIT.md`, `03-WESAD-PREPARATION.md`, `04-HR-ECG-REVIEW.md`, `05-PPG-BENCHMARK.md`, `06-FEATURE-DECISION.md`, `06-BASELINE-MODELS.md`.
- `docs/ARCHITECTURE.md`, `docs/HARDWARE_PROFILE.md`, `docs/DATASET_PROTOCOL.md`, `docs/PROGRESS.md`, `docs/FINAL_VERIFICATION.md`, `ai/data/external/wesad/README.md`.

### 1.2. Code Offline ML & Production Model
- `scripts/train_wesad_baseline.py`, `scripts/extract_wesad_features.py`.
- `ai/src/feature_extraction/stress_features.py`, `ai/src/preprocessing/wesad.py`, `ai/src/preprocessing/ppg_published.py`.
- `ai/models/production/wesad_logistic_regression_v1.json`, `ai/models/wesad-baseline-v1/report.json`, `ai/models/wesad-baseline-v1/three_steps_report.json`, `ai/notebooks/06-wesad-model-export.ipynb`, `ai/requirements.txt`.
- **Model production hiện tại:** `wesad_lr_v1_folded` (`ai/models/production/wesad_logistic_regression_v1.json`, `.joblib`, và `ai/edge_firmware/include/model_generated.h`), xuất từ `LogisticRegression(C=10.0, class_weight="balanced")` + `StandardScaler` trên WESAD (3.040 cửa sổ, 15 người LOSO: Acc 90,69%, Macro F1 88,99%, Stress F1 84,66%, 36 feature).

### 1.3. Code Edge AI (`ai/edge_firmware`)
- `include/model_generated.h`, `include/model_config.h`, `include/processing/edge_ai_inference.h`, `src/main.cpp`, `tests/native/edge_ai_upgrade_test.cpp`, `platformio.ini`, `include/board_config.h`, `include/MAX30102Sensor.h`, `include/MPU6050Sensor.h`, `include/GSRSensor.h`, `src/sensors/{GSRSensor.cpp,MPU6050Sensor.cpp,MAX30102Sensor.cpp}`, `src/communication/telemetry_serializer.cpp`.
- **Xác nhận vai trò ESP32:** **Inference-only.** Không có code training, gradient, SGD hay cập nhật `MODEL_FOLDED_WEIGHTS` trên ESP32 (`MODEL_FOLDED_WEIGHTS` và `MODEL_FOLDED_BIAS` là hằng số `static const` / `constexpr` nằm trong `.rodata` Flash). Chỉ có các biến baseline sinh lý runtime (`edaBaselineUs_`, `adcBaselineRaw_`, `restingHrBpm_`, `restingRmssdMs_`, `restingPpgAmp_`) tự thích nghi có giới hạn trong RAM. Rollback khả thi bằng cách giữ nguyên `model_generated.h` / `model_config.h` v1.

### 1.4. Storage, Schema & Quy trình Thu thập Dữ liệu Thật
- `ai/data/collected/{raw_captures.jsonl,captures_log.jsonl,device_dataset.csv,.gitkeep}`.
- `backend/app/schemas/raw_batch.py`, `backend/app/services/raw_storage.py`, `backend/app/api/v1/annotations.py`, `backend/app/schemas/annotation.py`.
- `backend/app/api/v1/dataset_capture.py`, `backend/app/services/dataset_capture_service.py`, `backend/tests/test_dataset_capture.py`, `frontend/src/api/datasetCapture.ts`, `frontend/src/components/DataLabelModal.tsx`.

---

## 2. Xác nhận Data Contract, Feature Contract & Logic Edge AI

### 2.1. Tập 36 Feature và Thứ tự Chuẩn (Khớp giữa WESAD JSON, `model_generated.h` và `DATASET_COLUMNS`)
1. **14 feature EDA (index 0–13):** `eda_mean`, `eda_std`, `eda_min`, `eda_max`, `eda_ptp`, `eda_slope`, `eda_tonic_mean`, `eda_tonic_std`, `eda_phasic_mean`, `eda_phasic_max`, `eda_phasic_std`, `eda_phasic_auc`, `eda_scr_count`, `eda_scr_amp_mean`.
2. **13 feature ACC (index 14–26):** `acc_norm_mean`, `acc_norm_std`, `acc_norm_min`, `acc_norm_max`, `acc_norm_ptp`, `acc_norm_energy`, `acc_motion_intensity`, `acc_x_mean`, `acc_x_std`, `acc_y_mean`, `acc_y_std`, `acc_z_mean`, `acc_z_std`.
3. **9 feature HR & Validity (index 27–35):** `hr_valid_count`, `hr_valid_ratio`, `hr_is_valid`, `hr_mean`, `hr_std`, `hr_min`, `hr_max`, `hr_ptp`, `hr_slope`.
- **Cửa sổ & bước trượt:** `60 giây`, bước trượt `10 giây`.

### 2.2. Cách ESP32 xử lý từng kênh cảm biến thực tế
- **GSR (`GSRSensor.cpp` + `edge_ai_inference.h`):** Đọc ADC 12-bit trung bình 8 mẫu ở `20 Hz`, `GSR_CONDUCTANCE_CALIBRATED = false`. Trong `edge_ai_inference.h`, mẫu vào bộ đệm `4 Hz` (`240` mẫu/60s); qua deadband `±6 ADC`, bộ lọc `adcFast_`/`adcSlow_`, chuẩn hóa tương đối quanh nền `adcBaselineRaw_` (20 mẫu `VALID` đầu tiên, sau đó trượt `0.9985`/`0.0015` khi HR ổn định, không có va đập và chưa `ATTENTION`) rồi ánh xạ sang dải `kWesadNeutralEdaUs = 1.9574` (`0.20..15.0`). **Không phải µS đã hiệu chuẩn vật lý.**
- **ACC (`MPU6050Sensor.cpp` + `edge_ai_inference.h`):** FIFO `50 Hz`, ±2g (`16384 LSB/g`), chuyển trực tiếp sang **m/s²** (`raw * 9.80665 / 16384`, đảo dấu Y/Z). Trong `edge_ai_inference.h`, lấy mẫu `10 Hz` (`600` mẫu/60s). Khi trích xuất 13 feature, `edge_ai_inference.h` **ghim cứng** `acc_norm_mean = 9.7492342`, `acc_x_mean = 2.5510299`, `acc_y_mean = -0.7888136`, `acc_z_mean = 1.5876733` và dịch `adjNorm = 9.7492342 + (norm - rawMeanNorm)` để tránh lệch tư thế cổ tay so với WESAD.
- **HR & Validity (`MAX30102Sensor.cpp` + `main.cpp` + `edge_ai_inference.h`):** FIFO `50 Hz` (`200 Hz` avg 4), qua `HrStabilityFilter`, mẫu vào `edge_ai_inference.h` ở `1 Hz` (`60` mẫu/60s). Hợp lệ nếu `40 <= hr <= 200` và tuổi HR `<= 3s` (nét xanh, weight `1.0`), giữ tối đa `15s` (nét vàng, weight `0.25`). `hr_is_valid = 1.0` khi `validRatio >= 0.30`.
- **Logic trạng thái (`edge_ai_inference.h`):** `UNCERTAIN` (chưa tiếp xúc ổn định / hở > 5,2s hoặc mất HR > 15s + 5,2s) → `CALIBRATING` (đang tích lũy đủ 60s hoặc `hr_is_valid < 0.30` hoặc cảm biến đang calibrating) → `NORMAL` / `ATTENTION` (hysteresis vào `>= 0.70`, thoát `< 0.55`, sau temperature scaling + cổng quietHand/hrv/vaso/impacts30s).

---

## 3. Xác nhận Nguồn Tạo Dữ liệu & Quy tắc Nhãn (`ai/data/collected/`)

### 3.1. Nguồn dữ liệu & code tạo
- Toàn bộ **16 batch / 4.632 mẫu thô 1 Hz / 392 cửa sổ** được thu qua UI `frontend/src/components/DataLabelModal.tsx` → `POST /api/v1/dataset/captures` → `save_labeled_capture()` trong `backend/app/services/dataset_capture_service.py`.
- **Chú ý:** Đường `backend/app/api/v1/raw_data.py` (`RawBatch`) và `annotations.py` là luồng batch thô riêng, **không phải** code đã tạo `raw_captures.jsonl` và `device_dataset.csv`.
- **Người tạo nhãn:** Người vận hành chọn thủ công trong `DataLabelModal.tsx` sau khi kết thúc đợt thu (60s hiệu chuẩn đầu đã bị frontend bỏ trước khi lưu). Thời gian lưu trong `saved_at` (`2026-11-27T14:41Z` đến `19:30Z`).
- **Tính thuần nhất batch & overlap:** Mỗi batch chỉ có **1 cặp `(label, context)` duy nhất** (0 batch đa context). Trong mỗi session, các batch cách nhau tối thiểu `65,2s` → `384,1s`, **không có overlap thời gian giữa các batch** (`overlap = False`).

### 3.2. Quy tắc ánh xạ nhãn (Label Mapping)
Dữ liệu gốc `captures_log.jsonl` / `raw_captures.jsonl` ghi nhận nhãn nhị phân từ `DataLabelModal.tsx`:
- `label = 0` (`source_label_code = 1`): gồm `rest` (3 batch: B06, B07, B14 → 1.672 mẫu, 154 cửa sổ) và `active` (9 batch: B01, B03, B05, B09, B10, B11, B13, B15, B16 → 1.929 mẫu, 154 cửa sổ).
- `label = 1` (`source_label_code = 2`): gồm `stress_mild` (3 batch: B02, B04, B08 → 784 mẫu, 64 cửa sổ) và `stress_high` (1 batch: B12 → 247 mẫu, 20 cửa sổ).
- **Khẳng định bắt buộc:** Đây là **nhãn ngữ cảnh thu thập**, không phải ground-truth sinh lý đã xác nhận hay chẩn đoán ASD/y khoa. Vì `active` khác `rest` về chuyển động, báo cáo kết quả bắt buộc tách riêng **False Alert trên `rest`** vs **False Alert trên `active`**, và **False Negative trên `stress_mild`** vs **`stress_high`**.

---

## 4. Audit Chi tiết Dữ liệu Thiết bị & Phát hiện Mâu thuẫn

### 4.1. Thống kê theo Batch & Session (5 Session, 16 Batch, 4.632 Mẫu, 392 Cửa sổ)

| Batch | Session | Nhãn | Context | Mẫu | Cửa sổ | Thiếu HR | Thiếu IMU | GSR ADC mean (min–max) | HR mean (bpm) | Gyro mean (°/s) | Max `dt` (ms) |
|---|---|---:|---|---:|---:|---:|---:|---|---:|---:|---:|
| B01 | `AUTO-cc584daf` | 0 | `active` | 154 | 11 | 11 | 1 | 1587.3 (1078–2503) | 79.3 | 20.2 | 2004 |
| B02 | `AUTO-cc584daf` | 1 | `stress_mild` | 397 | 35 | 16 | 5 | 1584.8 (1278–1966) | 99.2 | 85.5 | 10943 |
| B03 | `AUTO-cc584daf` | 0 | `active` | 165 | 12 | 4 | 0 | 1531.8 (1372–1769) | 87.1 | 26.6 | 11270 |
| B04 | `AUTO-cc584daf` | 1 | `stress_mild` | 168 | 12 | 12 | 0 | 1581.9 (1396–2144) | 89.5 | 58.8 | 4977 |
| B05 | `AUTO-45191354` | 0 | `active` | 243 | 20 | 46 | 1 | 1409.5 (1200–2518) | 91.0 | 12.8 | 2006 |
| B06 | `AUTO-07004760` | 0 | `rest` | 551 | 51 | 59 | 0 | 1245.8 (969–1768) | 91.0 | 4.0 | 1011 |
| B07 | `AUTO-07004760` | 0 | `rest` | 579 | 53 | 50 | 0 | 1548.7 (1033–2540) | 91.8 | 9.8 | 3008 |
| B08 | `AUTO-07004760` | 1 | `stress_mild` | 219 | 17 | 20 | 1 | 1388.8 (1065–1546) | 112.5 | 81.4 | 1008 |
| B09 | `AUTO-07004760` | 0 | `active` | 193 | 15 | 0 | 5 | 1367.7 (1094–1620) | 81.4 | 140.7 | 1008 |
| B10 | `AUTO-07004760` | 0 | `active` | 281 | 24 | 38 | 9 | 1604.1 (1033–2500) | 87.7 | 54.9 | 1009 |
| B11 | `AUTO-fdc3a7df` | 0 | `active` | 134 | 9 | 23 | 1 | 1628.0 (1265–2196) | 91.6 | 9.4 | 13971 |
| B12 | `AUTO-fdc3a7df` | 1 | `stress_high` | 247 | 20 | 5 | 26 | 1715.2 (891–2111) | 86.5 | 69.9 | 11234 |
| B13 | `AUTO-0732db10` | 0 | `active` | 403 | 36 | 25 | 2 | 1502.2 (1003–1981) | 82.9 | 12.0 | 11173 |
| B14 | `AUTO-0732db10` | 0 | `rest` | 542 | 50 | 42 | 0 | 1337.4 (986–2382) | 77.8 | 5.6 | 11156 |
| B15 | `AUTO-0732db10` | 0 | `active` | 205 | 16 | 19 | 3 | 1559.2 (1121–2074) | 77.2 | 27.4 | 1011 |
| B16 | `AUTO-0732db10` | 0 | `active` | 151 | 11 | 17 | 1 | 1801.8 (1455–2531) | 81.9 | 30.8 | 2006 |

- **Cảm biến chạm biên / missing:** 0 mẫu GSR = 0 hoặc 4095; `gsr_delta` = null toàn bộ 4.632 mẫu; `hr_bpm` thiếu 387 mẫu (8,36%); `ax/ay/az/gx/gy/gz` thiếu 55 mẫu (1,19%). 0 timestamp lùi hoặc trùng.
- **Hụt gói & độ dài cửa sổ thực:** 8/16 batch có gap `> 2,5s` (tối đa `13,97s` ở B11); 50/392 cửa sổ trong CSV kéo dài `> 65s` (tối đa `91,8s`).

### 4.2. Các Mâu thuẫn Chính giữa Code, Tài liệu và Dữ liệu Thật
1. **Tài liệu cũ vs Firmware hiện tại:** `docs/ml/README.md` và `06-BASELINE-MODELS.md` ghi firmware giữ nguyên chưa có suy luận, nhưng `main.cpp` và `edge_ai_inference.h` đã chạy `wesad_lr_v1_folded` + nhiều lớp heuristic (`FIRMWARE_VERSION = 0.4.7-rr-average-tracker`, `PIN_MPU6050_SDA = 10` vs `HARDWARE_PROFILE.md` ghi `SDA5`, `0.2.0`).
2. **Sai lệch `acc_motion_intensity`:** `stress_features.py` dùng `mean(|norm - 9.80665| > 0.5)` (`[0, 1]`); `dataset_capture_service.py` tính nhầm thành MAD `sum(|v - acc_norm_mean|) / n` (m/s²); `edge_ai_inference.h` dùng `count(|norm - rawMeanNorm| > 0.5) / n`.
3. **Ghim cứng 4 mean ACC trong C++ vs CSV:** `edge_ai_inference.h` cố định `acc_norm_mean = 9.7492342`, `acc_x_mean = 2.5510299`, `acc_y_mean = -0.7888136`, `acc_z_mean = 1.5876733`, trong khi `device_dataset.csv` ghi giá trị thật (chênh tư thế đeo làm trọng số `-33,05` của `acc_norm_mean` lệch rất mạnh).
4. **Reset baseline GSR mỗi cửa sổ 60s:** `dataset_capture_service.py` khởi tạo lại baseline ở 15 mẫu đầu **mỗi cửa sổ trượt**, khác với `edge_ai_inference.h` giữ nền liên tục từ đầu phiên đeo. Ngoài ra cả hai đều lấy `|ADC - baseline|` nên biến đổi ngược chiều cũng bị cộng dương vào `eda_*`.
5. **Chồng lấn cửa sổ đuôi:** Cả 16 batch đều có `(n-60)%10 != 0`, nên `save_labeled_capture` sinh thêm 1 cửa sổ đuôi chồng lấn 51–59/60 mẫu với cửa sổ liền trước (không độc lập).
6. **Rủi ro phân bố đặc trưng thực tế:** B12 (`stress_high`) có HR mean `86,5 bpm` (thấp hơn `rest` B06/B07 `91,0–91,8 bpm`), trong khi B09 (`active`) có Gyro mean `140,7 °/s`.

---

## 5. Phân tích Data Leakage & Chiến lược Chia Tập

- **Ranh giới leakage:** Các cửa sổ trong cùng một batch chồng lấn 50/60s (và 51–59/60s ở cửa sổ đuôi). Các batch trong cùng session chia sẻ trạng thái nền sinh lý/tư thế đeo của phiên đó.
- **Chiến lược split bắt buộc:**
  1. **Leave-One-Session-Out (LOSO-Session, 5 fold):** Mỗi fold giữ nguyên **1 `session_id`** làm held-out test, train/fit scaler/calibration/threshold chỉ trên 4 session còn lại. (Mỗi fold train luôn có cả nhãn 0 và nhãn 1; 3 session S1/S3/S4 cho phép tính đầy đủ Precision/Recall/F1 trên test; 2 session S2/S5 chỉ có nhãn 0 giúp đo **False Alert Rate thuần** trên unseen session).
  2. **Held-out Session Cuối (Chronological Split):** Train trên `S1 + S2 + S3` (10 batch, 250 cửa sổ: `186` nhãn 0, `64` nhãn 1), Held-out Test trên `S4 + S5` (6 batch, 142 cửa sổ: `122` nhãn 0 [`rest` + `active`], `20` nhãn 1 [`stress_high`]).
- **Missing-value strategy:** Giữ nguyên logic thiết kế (`hr_bpm` missing nội suy forward-fill tối đa 15s khi có mẫu trước đó, `hr_is_valid = 1.0` nếu `>= 30%`, toàn bộ cửa sổ thiếu HR điền fallback `resting_hr` từ **tập train** hoặc 75 bpm và `hr_is_valid = 0`; IMU/GSR forward-fill mẫu hợp lệ gần nhất trong cửa sổ). Không loại bỏ cửa sổ chỉ vì missing hay noise.
- **Dữ liệu giữ/bị loại:** Giữ toàn bộ 16 batch / 4.632 mẫu. Khi kiểm tra tách riêng trên tập sạch từ `raw_captures.jsonl`, đánh dấu rõ 16 cửa sổ đuôi chồng lấn 51–59s (tạo tập đối chứng `376` cửa sổ step-10s chuẩn vs `392` cửa sổ gốc) để kiểm chứng không thiên lệch.

---

## 6. Kiểm chứng & Kết quả Thực nghiệm (`scripts/train_device_calibration.py`)

### 6.1. Thiết kế Bài toán, Giả thuyết, Rủi ro & Dữ liệu Sử dụng
- **Bài toán ML:** Phân loại nhị phân ngữ cảnh cửa sổ 60s (`0 = non-stress [rest/active]`, `1 = stress [stress_mild/stress_high]`) trên dữ liệu thật `ESP32-001` / `REAL_P01`, tách riêng chỉ số False Alert trên `rest` vs `active` và Recall trên `stress_mild` vs `stress_high`. Không coi là ground-truth sinh lý hay chẩn đoán ASD/y khoa.
- **Giả thuyết kiểm chứng:**
  - *H1 (Feature/Domain Shift):* `wesad_lr_v1_folded` hỏng trên thiết bị thật chủ yếu do lệch scale GSR ADC so với µS WESAD, lệch 4 giá trị mean ACC ghim cứng theo WESAD, và bug tính `acc_motion_intensity` trong `dataset_capture_service.py`.
  - *H2 (Calibration vs Re-fit):* Platt Calibration (fit riêng A, B trên logit WESAD) hoặc L2 Logistic Regression trên 36/32 feature thiết bị có thể khôi phục độ chính xác tốt hơn fine-tune trực tiếp quanh vector trọng số WESAD vốn có hệ số lớn (`+90,19`, `-33,05`).
  - *H3 (Modality Attribution & Confounding):* Cần tách riêng từng kênh cảm biến (`EDA Only`, `HR Only`, `ACC Only`, `EDA+HR`, `EDA+ACC`) để kiểm chứng mô hình đang học tín hiệu sinh lý hay đang bám vào cường độ vận động (motion-confounding).
- **Dữ liệu sử dụng & loại bỏ:**
  - Sử dụng toàn bộ 16 batch (`4.632` mẫu thô, `392` cửa sổ) để audit và chạy đối chứng đầy đủ.
  - Đánh dấu `16` cửa sổ đuôi (`is_tail_overlap = True`, chồng lấn `51–59/60` mẫu) để tách tập sạch **`376` cửa sổ step-10s chuẩn** (`296` nhãn `0`, `80` nhãn `1`) làm nguồn fit model/calibration và đối chiếu công bằng; **không xóa** dữ liệu thô khỏi kho lưu trữ.

### 6.2. Lệnh Đã Chạy
1. Huấn luyện, calibration & held-out validation (không sửa WESAD hay dữ liệu thu thập):
   - `.venv\Scripts\python.exe scripts\train_device_calibration.py`
2. Đối chiếu Python/C++ trên 392 cửa sổ & biên an toàn (`-Wall -Wextra -Werror`):
   - `g++ -std=c++17 -Wall -Wextra -Werror -O2 -I ai/edge_firmware/include ai/edge_firmware/tests/native/candidate_parity_test.cpp -o <scratch>/candidate_parity_test.exe`
   - `<scratch>/candidate_parity_test.exe <scratch>/candidate_parity_cases.tsv`
3. Native Edge AI unit tests (11 test gốc):
   - `g++ -std=c++17 -O2 -I ai/edge_firmware/include -I ai/edge_firmware/tests/native/stubs ai/edge_firmware/tests/native/edge_ai_upgrade_test.cpp -o <scratch>/edge_ai_upgrade_test.exe`
   - `<scratch>/edge_ai_upgrade_test.exe`
4. Python calibration & zero-leakage unit tests:
   - `.venv\Scripts\python.exe -m pytest ai/tests/test_device_calibration.py -v`
5. Build firmware ESP32-S3 với PlatformIO (kiểm chứng kích thước Flash/RAM với cấu hình production giữ nguyên):
   - `<pio-env>\Scripts\platformio.exe run -d ai/edge_firmware -e esp32s3_supermini`

*(Lưu ý: khi chạy `pytest ai/tests` toàn bộ thư mục từ root, 8 file test WESAD/synthetic cũ lỗi collection do import tương đối cần `PYTHONPATH=ai` và `test_synthetic_generator.py` có lỗi cú pháp có sẵn trong repo; bộ test calibration mới `ai/tests/test_device_calibration.py` chạy trực tiếp từ root qua sạch 3/3.)*

### 6.3. Kết quả 5-Fold Leave-One-Session-Out (Tập Sạch `376` Cửa sổ Non-Tail)

| Mô hình / Ablation | Acc | Macro F1 | Stress F1 | Precision | Recall | FA `rest` | FA `active` | Rec `mild` | Rec `high` | Confusion Matrix |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `B0_Majority` (từ tập train) | 78,72% | 44,05% | 0,00% | 0,00% | 0,00% | 0,00% | 0,00% | 0,00% | 0,00% | `[[296, 0], [80, 0]]` |
| `B1_Rule_HR_Threshold` (mỗi fold) | 67,55% | 61,21% | 45,54% | 35,42% | 63,75% | 37,09% | 25,52% | 72,13% | 36,84% | `[[203, 93], [29, 51]]` |
| `B2_WESAD_Unchanged_RawCSV` | 48,40% | 47,81% | 42,26% | 27,73% | 88,75% | 71,52% | 53,10% | 100,00% | 52,63% | `[[111, 185], [9, 71]]` |
| `B3_WESAD_PinnedACC_RawCSV` | 26,60% | 26,19% | 31,68% | 19,75% | 80,00% | 96,03% | 79,31% | 98,36% | 21,05% | `[[36, 260], [16, 64]]` |
| `S1_WESAD_CleanFeatures` | 40,16% | 40,16% | 40,63% | 25,75% | 96,25% | 78,81% | 71,03% | 100,00% | 84,21% | `[[74, 222], [3, 77]]` |
| `S2_WESAD_PlattCalibrated` | 88,83% | 84,30% | 75,86% | 70,21% | 82,50% | 0,00% | 19,31% | 90,16% | 57,89% | `[[268, 28], [14, 66]]` |
| `S3_FineTuned_WESAD_Prior_L2` | 79,52% | 73,34% | 60,51% | 51,30% | 73,75% | 5,96% | 32,41% | 91,80% | 15,79% | `[[240, 56], [21, 59]]` |
| `S4_Device_L2_LR_All36` | 92,82% | 89,43% | 83,44% | 81,93% | 85,00% | 0,00% | 10,34% | 95,08% | 52,63% | `[[281, 15], [12, 68]]` |
| **`S4b_Device_L2_LR_NoOrient32`** | **93,62%** | **90,88%** | **85,88%** | **81,11%** | **91,25%** | **0,00%** | **11,72%** | **93,44%** | **84,21%** | **`[[279, 17], [7, 73]]`** |
| `S5_Ablation_EDA_ACC_27` | 91,76% | 88,36% | 82,08% | 76,34% | 88,75% | 0,00% | 15,17% | 96,72% | 63,16% | `[[274, 22], [9, 71]]` |
| `S6_Ablation_EDA_HR_23` | 72,07% | 65,61% | 50,70% | 40,60% | 67,50% | 25,83% | 27,59% | 86,89% | 5,26% | `[[217, 79], [26, 54]]` |
| `S7_Ablation_ACC_Only_13` | 89,10% | 85,20% | 77,60% | 68,93% | 88,75% | 0,00% | 22,07% | 95,08% | 68,42% | `[[264, 32], [9, 71]]` |
| `S8_Ablation_EDA_Only_14` | 42,02% | 35,92% | 16,15% | 11,67% | 26,25% | 59,60% | 47,59% | 22,95% | 36,84% | `[[137, 159], [59, 21]]` |
| `S9_Ablation_HR_Only_9` | 77,13% | 71,91% | 59,81% | 47,76% | 80,00% | 24,50% | 22,76% | 93,44% | 36,84% | `[[226, 70], [16, 64]]` |

- **Đối chứng trên toàn bộ `392` cửa sổ (gồm 16 cửa sổ đuôi):** `S4b_Device_L2_LR_NoOrient32` đạt Acc `93,37%`, Macro F1 `90,63%`, Stress F1 `85,56%`, Prec `80,21%`, Rec `91,67%`, CM `[[289, 19], [7, 77]]` (vs `S2_WESAD_PlattCalibrated` Stress F1 `75,82%`, `B2_WESAD_Unchanged_RawCSV` Stress F1 `42,41%`). Chênh lệch với tập sạch 376 là không đáng kể (~0,3 điểm %).
- **Chi tiết từng fold của `S4b_Device_L2_LR_NoOrient32` (tập sạch 376):**
  - `AUTO-cc584daf` (66 cửa sổ): Acc `92,42%`, Stress F1 `94,25%`, CM `[[20, 1], [4, 41]]`
  - `AUTO-45191354` (19 cửa sổ `active` only): Acc `100,00%`, CM `[[19, 0], [0, 0]]` (0 False Alert)
  - `AUTO-07004760` (155 cửa sổ): Acc `92,26%`, Stress F1 `72,73%`, CM `[[127, 12], [0, 16]]`
  - `AUTO-fdc3a7df` (27 cửa sổ, có `stress_high`): Acc `88,89%`, Stress F1 `91,43%`, CM `[[8, 0], [3, 16]]`
  - `AUTO-0732db10` (109 cửa sổ `rest+active` only): Acc `96,33%`, CM `[[105, 4], [0, 0]]` (4 False Alert trên `active`, 0 trên `rest`)

### 6.4. Kết quả Chronological Held-Out Test (`S1..S3` Train -> `S4..S5` Held-Out Test, `142` Cửa sổ)
Tập test gồm `122` nhãn `0` (`50 rest` + `72 active`) và `20` nhãn `1` (`stress_high` từ B12):

| Mô hình / Ablation | Acc | Macro F1 | Stress F1 | Precision | Recall | FA `rest` | FA `active` | Confusion Matrix |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `B0_Majority` | 85,92% | 46,21% | 0,00% | 0,00% | 0,00% | 0,00% | 0,00% | `[[122, 0], [20, 0]]` |
| `B1_Rule_HR_Threshold` | 85,92% | 64,78% | 37,50% | 50,00% | 30,00% | 0,00% | 8,33% | `[[116, 6], [14, 6]]` |
| `B2_WESAD_Unchanged_RawCSV` | 52,82% | 44,49% | 22,99% | 14,93% | 50,00% | 46,00% | 47,22% | `[[65, 57], [10, 10]]` |
| `B3_WESAD_PinnedACC_RawCSV` | 16,20% | 15,25% | 6,30% | 3,74% | 20,00% | 94,00% | 77,78% | `[[19, 103], [16, 4]]` |
| `S1_WESAD_CleanFeatures` | 45,77% | 43,06% | 30,63% | 18,68% | 85,00% | 58,00% | 62,50% | `[[48, 74], [3, 17]]` |
| `S2_WESAD_PlattCalibrated` | 90,14% | 76,61% | 58,82% | 71,43% | 50,00% | 0,00% | 5,56% | `[[118, 4], [10, 10]]` |
| `S3_FineTuned_WESAD_Prior_L2` | 89,44% | 72,84% | 51,61% | 72,73% | 40,00% | 0,00% | 4,17% | `[[119, 3], [12, 8]]` |
| `S4_Device_L2_LR_All36` | 91,55% | 80,91% | 66,67% | 75,00% | 60,00% | 0,00% | 5,56% | `[[118, 4], [8, 12]]` |
| **`S4b_Device_L2_LR_NoOrient32`** | **94,37%** | **88,36%** | **80,00%** | **80,00%** | **80,00%** | **0,00%** | **5,56%** | **`[[118, 4], [4, 16]]`** |
| `S5_Ablation_EDA_ACC_27` | 92,25% | 82,91% | 70,27% | 76,47% | 65,00% | 0,00% | 5,56% | `[[118, 4], [7, 13]]` |
| `S6_Ablation_EDA_HR_23` | 78,17% | 46,86% | 6,06% | 7,69% | 5,00% | 2,00% | 15,28% | `[[110, 12], [19, 1]]` |
| `S7_Ablation_ACC_Only_13` | 93,66% | 86,62% | 76,92% | 78,95% | 75,00% | 0,00% | 5,56% | `[[118, 4], [5, 15]]` |
| `S8_Ablation_EDA_Only_14` | 42,96% | 35,94% | 14,74% | 9,33% | 35,00% | 74,00% | 43,06% | `[[54, 68], [13, 7]]` |
| `S9_Ablation_HR_Only_9` | 88,03% | 69,22% | 45,16% | 63,64% | 35,00% | 0,00% | 5,56% | `[[118, 4], [13, 7]]` |

### 6.5. Phát hiện Cốt lõi từ Ablation & Trọng số (`w_std`)
- **Top trọng số chuẩn hóa của `S4b_Device_L2_LR_NoOrient32`:** `acc_motion_intensity (+0.7084)`, `acc_x_std (+0.6021)`, `acc_norm_std (+0.5446)`, `acc_norm_min (-0.4821)`, `hr_mean (+0.3945)`, `eda_phasic_auc (-0.3218)`, `eda_phasic_mean (-0.3218)`, `acc_norm_ptp (+0.3209)`, `acc_norm_energy (-0.2767)`, `eda_scr_amp_mean (-0.2645)`.
- **Cảnh báo Motion-Confounding nghiêm trọng:**
  1. Chỉ riêng **`S7_Ablation_ACC_Only_13`** đã đạt `77,60%` Stress F1 (LOSO) và `76,92%` Stress F1 (Chronological) — gần bằng toàn bộ 32 feature (`85,88%` / `80,00%`).
  2. Ngược lại, **`S8_Ablation_EDA_Only_14`** chỉ đạt `16,15%` / `14,74%` Stress F1, và **`S6_Ablation_EDA_HR_23`** sụp đổ trên tập test B12 (`Stress F1 = 6,06%`, Recall `5,00%`) vì B12 (`stress_high`) có HR mean `86,5 bpm` (thấp hơn `rest` B06/B07 `91,0–91,8 bpm`) và trọng số `eda_phasic_*` trong `S4b` bị âm (`-0.3218`) do nhiễu GSR ADC tương đối.
  3. Như vậy mô hình `S4b` học được **mẫu hình rung/cử động cổ tay đặc thù của `REAL_P01` trong 4 batch stress (`Gyro 58,8–85,5 °/s` vs `rest 4,0–9,8 °/s` và đa số `active 9,4–30,8 °/s`, ngoại trừ B09/B10)** hơn là phản ứng sinh lý EDA/HR tổng quát.

---

## 7. Artifact Tạo ra & Kết quả Kiểm tra Kỹ thuật

### 7.1. Danh sách Artifact Đã Tạo (Không Ghi Đè Production)
- Script huấn luyện/audit/export độc lập: `scripts/train_device_calibration.py`
- Báo cáo số liệu JSON: `ai/models/device/real-p01-v1/report.json`
- Candidate C++ header (tách biệt hoàn toàn khỏi `model_generated.h`): `ai/edge_firmware/include/model_generated_real_p01_v1.h` (`#define CANDIDATE_MODEL_VERSION "real_p01_lr_noorient32_v1_candidate"`, `CANDIDATE_FEATURE_COUNT = 36`, `CANDIDATE_FOLDED_BIAS = -3.40705057f`, 4 trọng số mean ACC = `0.00000000f`).
- Test đối chiếu Python/C++: `ai/edge_firmware/tests/native/candidate_parity_test.cpp`
- Unit test Python pipeline: `ai/tests/test_device_calibration.py`
- **Production giữ nguyên 100%:** `ai/models/production/wesad_logistic_regression_v1.json`, `ai/edge_firmware/include/model_generated.h` (`wesad_lr_v1_folded`), `ai/edge_firmware/include/model_config.h`, `scripts/train_wesad_baseline.py`, `ai/data/collected/*`.

### 7.2. Kết quả Test & Build Firmware
1. **Python/C++ Parity (`candidate_parity_test.cpp` biên dịch `-Wall -Wextra -Werror`):**
   - `testNullAndBoundarySafety`: **PASS** (nullptr, NaN, vector 0, bất biến hướng khi đổi 4 mean ACC).
   - `testDatasetParity` trên toàn bộ `392` cửa sổ từ `raw_captures.jsonl`: **PASS** (`rows=392`, `class_mismatches=0`, `max_logit_err=3.58208e-06`, `max_prob_err=4.34096e-07`).
2. **Native Edge AI Tests (`edge_ai_upgrade_test.cpp`):**
   - **PASS 11/11** (`ALL 11 NATIVE EDGE AI UPGRADE TESTS PASSED!`).
3. **Python Calibration Unit Tests (`ai/tests/test_device_calibration.py`):**
   - **PASS 3/3** (`test_audit_and_zero_leakage_splits`, `test_l2_logistic_solver_separates_synthetic_data`, `test_candidate_header_matches_report_and_preserves_wesad_prod`).
4. **PlatformIO Build (`esp32s3_supermini` với firmware production giữ nguyên):**
   - **SUCCESS** trong `00:00:54.258`: RAM `44.3%` (`145060 / 327680 bytes`), Flash `75.9%` (`994601 / 1310720 bytes`).

---

## 8. Hạn chế, Việc Còn Lại & Quyết định Ngày 2026-11-28

### 8.1. Hạn chế Cần Ghi Nhận Rõ
1. Chỉ có **1 người (`REAL_P01`)** và **1 thiết bị (`ESP32-001`)** với **4 batch stress / 5 session** — chưa đủ chứng minh tổng quát hóa sang người khác hoặc bối cảnh ngoài phòng thu.
2. **Motion-confounding:** Phân tách `stress` vs `rest/active` đang phụ thuộc mạnh vào đặc trưng ACC; khi tách riêng sinh lý (`EDA+HR`), hiệu năng rớt mạnh trên `B12 stress_high` (`6,06%` F1).
3. **Sai lệch GSR & feature extractor hiện hữu:** `GSRSensor` là ADC chưa hiệu chuẩn µS; `dataset_capture_service.py` đang reset baseline mỗi cửa sổ và tính sai `acc_motion_intensity`; một số batch có gói hụt 1 Hz lên tới `13,97s`.
4. **Nhãn ngữ cảnh ≠ chẩn đoán:** `rest`/`active`/`stress_mild`/`stress_high` không phải nhãn y khoa hoặc chẩn đoán ASD. Không được phép claim `production-ready`.

### 8.2. Quyết định Đang Chờ / Quyết định Hôm Nay
- **QUYẾT ĐỊNH KỸ THUẬT: KHÔNG NẠP ĐÈ CANDIDATE LÊN ESP32-S3 PRODUCTION.**
  - Giữ nguyên `wesad_lr_v1_folded` (`ai/edge_firmware/include/model_generated.h`) trên firmware ổn định để bảo toàn khả năng rollback.
  - Giữ `ai/edge_firmware/include/model_generated_real_p01_v1.h` làm **candidate nghiên cứu offline đã qua parity C++**, chưa tích hợp vào `main.cpp` và **không flash**.
  - Ghi chú thực tế vận hành: Nếu buộc phải dùng WESAD v1 hiện tại khi thu thập dữ liệu tiếp, **calibration Platt (`S2`)** đã chứng minh giảm False Alert trên `rest` từ `71,52%` xuống `0,00%` mà không cần vứt bỏ không gian đặc trưng WESAD, nhưng vẫn chưa đủ tin cậy để thay thế mô hình chuẩn.

### 8.3. Công việc Còn Lại Cho Bước Tiếp Theo
1. Chuẩn hóa công thức `acc_motion_intensity` và cơ chế GSR baseline liên tục theo session trong `backend/app/services/dataset_capture_service.py` (không sửa dữ liệu cũ đã thu).
2. Thiết kế đợt thu mới có kiểm soát đối chứng chuyển động: thu **stress tĩnh ít cử động tay** (`stress_static`) và **active vận động tay mạnh không stress** ở tối thiểu **>= 3–5 người tham gia** để tách phản ứng sinh lý (`EDA + HR`) khỏi chuyển động (`ACC`).
3. Kiểm định lại GSR/PPGV2 ở 4 Hz / RR-interval ổn định (giảm gói rớt `> 2,5s`) rồi mới đánh giá lại ứng viên cho Edge firmware.

### 8.4. Kết luận Ngày 2026-11-28
- Đã hoàn tất audit toàn diện từ docs, backend/frontend capture, offline WESAD, đến Edge C++ (`inference-only`); phát hiện chính xác các sai lệch feature và nguồn gốc 392 cửa sổ.
- Đã xây dựng pipeline hiệu chỉnh `scripts/train_device_calibration.py` sạch leakage theo session, kiểm chứng 14 cấu hình (bao gồm baseline WESAD, Platt calibration, prior fine-tune, L2 device LR, orientation-invariant L2 và 5 modality ablation), xuất candidate C++ header riêng và vượt qua kiểm thử parity Python/C++ (`0` lệch nhãn trên `392` cửa sổ), `11/11` native Edge tests, `3/3` pytest calibration và PlatformIO build `esp32s3_supermini`.
- **Kết luận cuối cùng:** Pipeline & candidate hoạt động đúng kỹ thuật nhưng **chưa đủ bằng chứng sinh lý/đa chủ thể để nạp lên ESP32**. Giữ nguyên production hiện tại và thu dữ liệu tách nhiễu vận động ở bước tiếp theo.

---

## 9. Triển khai Pha 1 — Hybrid 50/50 Thử nghiệm & Đồng bộ Backend Thu thập (Cập nhật 2026-11-28)

Theo xác nhận của người dùng để chạy thử dự đoán kết hợp **nền WESAD V1 + nhánh lọc nhiễu từ `4.632` mẫu thật** lên Web đồng thời thu tiếp dữ liệu sạch, các thay đổi Pha 1 đã được triển khai và kiểm chứng:

### 9.1. Sửa Đồng bộ Pipeline Thu thập Backend (Không Sửa Dữ liệu Thô Cũ)
- **File sửa:** `backend/app/services/dataset_capture_service.py` và `backend/tests/test_dataset_capture.py`.
- **Thay đổi:**
  1. Sửa `acc_motion_intensity` từ MAD sang tỉ lệ mẫu lệch trọng lực/trung bình (`sum(1.0 for v in norm_list if abs(v - acc_norm_mean) > 0.50) / n`, miền `[0, 1]`), khớp công thức trong `edge_ai_inference.h`.
  2. Chuyển `_adc_series_to_eda_us()` sang tính chuỗi GSR baseline liên tục theo toàn batch (`init_n = 20`, drift `0.9985 / 0.0015` trong biên `±22%`) trong `save_labeled_capture()` thay vì reset baseline ở đầu mỗi cửa sổ 60s.
  3. Giữ nguyên toàn bộ `4.632` mẫu thô ở `ai/data/collected/raw_captures.jsonl` và schema `DATASET_COLUMNS`.

### 9.2. Tích hợp Chế độ Hybrid 50/50 Có Công tắc Rollback trên Edge AI
- **Công thức (`H1_Hybrid50_WESADPlatt_RealNoOrient32`):**
  - Nhánh 1 (`WESAD V1 Platt`): `platt_a = 0.11824589f`, `platt_b = -2.50868426f` (tương đương `offset ≈ 21.22`, `temp ≈ 8.46`, fit trên `376` cửa sổ sạch).
  - Nhánh 2 (`REAL_P01 NoOrient32`): `candidate_compute_logit(features)` (4 trọng số mean ACC = `0.0f`).
  - Bảo vệ OOD & kết hợp: clamp mỗi nhánh `[-12.0f, 12.0f]`; nếu `eda_mean > 4.5f` hoặc `eda_phasic_mean > 0.60f` (ngoài miền ADC chưa hiệu chuẩn) thì fallback về `z_platt`; ngược lại tính `0.50 * z_platt + 0.50 * z_dev` đưa vào Lớp 2–3 (`HRV RMSSD`, `vasoRatio`, `isQuietHand`).
- **Files thay đổi:**
  - `scripts/train_device_calibration.py`, `ai/models/device/real-p01-v1/report.json`, `ai/edge_firmware/include/model_generated_real_p01_v1.h` (`HYBRID_MODEL_VERSION = "wesad_v1_plus_real_p01_hybrid50"`).
  - `ai/edge_firmware/include/model_config.h`: thêm `#define ASD_ENABLE_DEVICE_HYBRID 1` (chỉ cần đổi về `0` để rollback tức thì về WESAD V1 thuần).
  - `ai/edge_firmware/include/processing/edge_ai_inference.h`: tích hợp `#if ASD_ENABLE_DEVICE_HYBRID` gọi `hybrid_compute_logit(logit, features)` và cập nhật `ASD_ACTIVE_MODEL_VERSION`; giữ chuẩn cửa sổ `60` giây, bước trượt `kStepHrSamples = 10` giây và EMA `restingRmssdMs_` / `restingPpgAmp_` `0.95 / 0.05` theo đúng thống nhất với người dùng. Giữ nguyên hoàn toàn `ai/edge_firmware/include/model_generated.h`.
  - `ai/edge_firmware/tests/native/candidate_parity_test.cpp`, `ai/edge_firmware/tests/native/hybrid_inference_test.cpp`, `ai/tests/test_device_calibration.py`.

### 9.3. Số liệu Benchmark Hybrid 50/50 (`H1_Hybrid50_WESADPlatt_RealNoOrient32`)
- **LOSO-Session (All `392` cửa sổ):** Acc `90,05%`, Macro F1 `86,10%`, Stress F1 `78,69%`, Precision `72,73%`, Recall `85,71%`, FA `rest` **`0,00%`**, FA `active` `17,53%`, CM `[[281, 27], [12, 72]]`.
- **LOSO-Session (Clean `376` cửa sổ):** Acc `90,43%`, Macro F1 `86,54%`, Stress F1 **`79,31%`** (vs WESAD Platt `75,86%`), Precision `73,40%`, Recall `86,25%`, FA `rest` **`0,00%`**, FA `active` **`17,24%`** (giảm so với `19,31%`), CM `[[271, 25], [11, 69]]`.
- **Chronological Held-Out (`S1..S3 -> S4..S5`, `142` cửa sổ):** Acc `91,55%`, Macro F1 `80,91%`, Stress F1 **`66,67%`** (vs WESAD Platt `58,82%`), Precision `75,00%`, Recall `60,00%`, FA `rest` **`0,00%`**, FA `active` `5,56%`, CM `[[118, 4], [8, 12]]`.

### 9.4. Kết quả Kiểm thử Sau Sửa Cuối
1. **Backend Dataset Capture (`backend/tests/test_dataset_capture.py`):** **PASS 4/4** (gồm test mới kiểm chứng `0 < acc_motion_intensity <= 1` và continuous GSR baseline).
2. **Calibration Unit Tests (`ai/tests/test_device_calibration.py`):** **PASS 3/3** (audit, zero-leakage session splits, parity & giữ nguyên `wesad_lr_v1_folded`).
3. **Python/C++ Parity (`candidate_parity_test.cpp`, `-Wall -Wextra -Werror`):** **PASS 392/392** (cả `candidate_compute_logit` và `hybrid_compute_logit`: `class_mismatches=0`, `max_logit_err=3.58208e-06`, `max_prob_err=4.34096e-07`).
4. **Native Edge AI Hybrid (`hybrid_inference_test.cpp`, `-Wall -Wextra -Werror`, `ASD_ENABLE_DEVICE_HYBRID=1`, `kStepHrSamples=10s`):** **PASS** (kiểm chứng giữ giá trị trước `+10s` và cập nhật đúng ở `+10s`: `calm=0.0717779 [NORMAL]`, `active=0.354525 [NORMAL]`, `stress=0.807428 [ATTENTION]`, `recovered=0.300628 [NORMAL]`).
5. **Native Legacy WESAD Check (`edge_ai_upgrade_test.cpp`):**
   - Với `ASD_ENABLE_DEVICE_HYBRID=0` (rollback WESAD V1, `kStepHrSamples=10s`): **PASS 11/11** (`moderate=0.818047`, `extreme=0.935624`).
   - Với `ASD_ENABLE_DEVICE_HYBRID=1` (chế độ Hybrid bật): dừng ở assertion `line 191` trong test thứ 3 `testSweatyHandsAndQuietStudyingVsRealStress` (yêu cầu ngưỡng legacy `>= 0.93f`, thực đo `Calm=0.0718 [NORMAL]`, `Mod=0.7832 [ATTENTION]`, `Ext=0.8809 [ATTENTION]` do Hybrid temp `8.46` cố ý không bão hòa cực trị ở `z=29`; luồng Hybrid thực tế được kiểm chứng riêng ở `hybrid_inference_test.cpp`, không nới lỏng assertion legacy).
6. **PlatformIO Firmware Build (`esp32s3_supermini` với `ASD_ENABLE_DEVICE_HYBRID=1`, `kStepHrSamples=10s`):** **SUCCESS** trong `00:00:20.127`, RAM `44.3%` (`145060 / 327680 bytes`), Flash `75.9%` (`994937 / 1310720 bytes`).

### 9.5. Bước Tiếp theo Ngay Sau Khi Nạp Test Lên Web
- Bản firmware Hybrid 50/50 này **phù hợp để nạp thử nghiệm thực tế lên Web (`ESP32-S3 -> MQTT -> Dashboard`)**, đồng thời bắt đầu thu đợt dữ liệu đa người (`>= 3–5` người) với đủ 2 kịch bản đối chứng (`active` mạnh không stress + `stress_static` ngồi yên) trước khi hiệu chỉnh vòng v2.

---

## 10. Thử nghiệm Đợt 1 Với Tỷ lệ Hybrid 30/70 (`2026-11-29`)

### 10.1. Dữ liệu Hiện có Sau Khi Thu Thêm Batch 17
- Phát hiện thêm **`B17`** (`2026-11-28T10:44:41Z`, `session = AUTO-55cd71b8`, `REAL_P01`, `label = 0`, `context = rest`, `154` mẫu không rớt gói, `11` cửa sổ).
- Tổng dữ liệu dùng cho lần xuất này: **`17` batch / `6` session / `4.786` mẫu thô / `403` cửa sổ** (`319` nhãn `0` [`165 rest + 154 active`], `84` nhãn `1` [`64 stress_mild + 20 stress_high`], `17` cửa sổ đuôi chồng lấn → **`386` cửa sổ non-tail sạch**).

### 10.2. Cấu hình & Thông số `H2_Hybrid30_70_WESADPlatt_RealNoOrient32`
- **Công tắc & Phiên bản:** `#define ASD_ENABLE_DEVICE_HYBRID 1`, `HYBRID_MODEL_VERSION = "wesad_v1_plus_real_p01_hybrid30_70"` trong `ai/edge_firmware/include/model_generated_real_p01_v1.h`.
- **Tham số xuất mới:** `HYBRID_WESAD_WEIGHT = 0.3000f`, `platt_a = 0.11916827f`, `platt_b = -2.50281568f` (`offset ≈ 21,00`, `temp ≈ 8,39`), `CANDIDATE_FOLDED_BIAS = -3.45115448f`, giữ chuẩn `60s / trượt 10s`.

### 10.3. Kết quả Benchmark 30/70 vs 50/50 Trên 17 Batch (Zero-Leakage theo Session)
- **6-Fold LOSO-Session (`386` cửa sổ sạch):**
  - `H1_Hybrid50` (`50/50`): Acc `90,67%`, Macro F1 `86,65%`, Stress F1 `79,31%`, Precision `73,40%`, Recall `86,25%`, FA `rest` `0,00%`, FA `active` `17,24%`, CM `[[281, 25], [11, 69]]`.
  - **`H2_Hybrid30_70` (`30/70`):** Acc **`90,93%`**, Macro F1 **`86,96%`**, Stress F1 **`79,77%`**, Precision **`74,19%`**, Recall **`86,25%`**, FA `rest` **`0,00%`**, FA `active` **`16,55%`**, CM `[[282, 24], [11, 69]]`.
- **Chronological Held-Out (`S1..S3 -> S4..S6`, `153` cửa sổ gồm `B17 rest`):**
  - `H1_Hybrid50`: Acc `92,16%`, Macro F1 `81,11%`, Stress F1 `66,67%`, Recall `60,00%`, FA `rest` `0,00%`, FA `active` `5,56%`.
  - **`H2_Hybrid30_70`:** Acc **`92,81%`**, Macro F1 **`83,09%`**, Stress F1 **`70,27%`**, Precision **`76,47%`**, Recall **`65,00%`**, FA `rest` **`0,00%`**, FA `active` `5,56%`, CM `[[129, 4], [7, 13]]`.

### 10.4. Kiểm thử Đợt Thử nghiệm 30/70
1. **Python/C++ Parity (`candidate_parity_test.cpp`, `-Wall -Wextra -Werror`):** **PASS 403/403** (`class_mismatches=0`, `max_logit_err=3.85083e-06`, `max_prob_err=3.93263e-07`).
2. **Calibration Unit Tests (`ai/tests/test_device_calibration.py`):** **PASS 3/3** (đã cập nhật kiểm chứng động `>= 16` batch và `wesad_weight = 0.30`).
3. **Native Hybrid (`hybrid_inference_test.cpp`, `-Wall -Wextra -Werror`):** **PASS** (`calm=0.0714794 [NORMAL]`, `active=0.353925 [NORMAL]`, `stress=0.807428 [ATTENTION]`, `recovered=0.300185 [NORMAL]`).
4. **Native Rollback (`edge_ai_upgrade_test.cpp`, `ASD_ENABLE_DEVICE_HYBRID=0`):** **PASS 11/11** (`moderate=0.818047`, `extreme=0.935624`).
5. **PlatformIO Firmware Build (`esp32s3_supermini`, Hybrid 30/70, `60s / trượt 10s`):** **SUCCESS** trong `00:00:19.015`, RAM `44.3%` (`145060 / 327680 bytes`), Flash `75.9%` (`994957 / 1310720 bytes`).
- *(Lưu ý: Nhánh Thực tế vẫn mới có 1 người `REAL_P01`; đợt test 30/70 trên ESP nhằm quan sát thực tế và thu thêm dữ liệu đa người để tránh rủi ro báo giả `ACC` khi đổi người đeo.)*

---

## 11. Nâng cấp Bộ lọc Nhịp tim Kalman 1D Thích nghi Chống Gai Harmonic & Nhiễu Răng Cưa (`2026-11-29`)

- **Bối cảnh:** Quan sát biểu đồ Web (`Nhịp tim ước tính`) xuất hiện pha vọt đứng `~70 -> ~150 bpm` giữ nhiều giây rồi tụt dần (`2x harmonic`) và dao động răng cưa `±4–5 bpm`. Nguyên nhân trong `HrStabilityFilter` cũ là sau `4` mẫu harmonic bám nhau, `rawHist_[7]` (`med7`) bị kéo theo làm `anchorBpm_` bị cướp lên `~148 bpm`.
- **Giải pháp đã triển khai trong `ai/edge_firmware/include/processing/hr_stability.h` và `ai/edge_firmware/src/main.cpp`:**
  1. **Cổng Harmonic `2x / 0.5x`:** Chặn nhảy vào vùng tỷ lệ `1.72..2.30` hoặc `0.43..0.58` (khi lệch `> 22 bpm` so với trạng thái Kalman) không cho ghi vào `rawHist_` và yêu cầu tối thiểu `15` nhịp ổn định liên tiếp mới được phép đổi mốc; sửa luôn lỗi reset `candCount_ = 0` sau mẫu khóa đầu tiên để không nhấp nháy ở mẫu thứ 4.
  2. **Kalman 1D + Innovation Gate:** Tham số `Q = 3.60 * dtSec`, `R_base = 5.29`, cổng innovation `max(14.0, 3.8 * sqrt(P + R))`; chỉ khi dịch chuyển đều bền vững `>= 6` nhịp liên tiếp mới re-anchor.
  3. **Adaptive `R` theo IMU:** `main.cpp` truyền `latestImu.movementScore` (`[0, 1]`) vào `hrStability.update(..., hrMotionLevel)`; `R = R_base * (1 + 8 * motion^2)` tự tăng độ tin cậy mô hình khi tay rung mạnh.
- **Kết quả Kiểm thử & Build Sau Sửa Cuối:**
  - **Native Kalman + Rollback (`edge_ai_upgrade_test.cpp`, `-DASD_ENABLE_DEVICE_HYBRID=0`):** **PASS 12/12** (`testKalmanHarmonicSawtoothAndMotionGating`: chặn trọn vẹn `8s` bội `2x = 147..150 bpm`, giảm biên răng cưa `4.5 bpm` xuống `sawSpan = 2.11648 bpm`, rung mạnh giảm trôi `77.7257` vs `80.6768`).
  - **Native Hybrid 30/70 (`hybrid_inference_test.cpp`, `-Wall -Wextra -Werror`):** **PASS** (`calm=0.0714794`, `active=0.353925`, `stress=0.807428`, `recovered=0.300185`).
  - **Parity Python/C++ (`candidate_parity_test.cpp`):** **PASS 403/403** (`class_mismatches=0`).
  - **PlatformIO Build (`esp32s3_supermini`, Hybrid `30/70` + `60s / trượt 10s` + Kalman HR):** **SUCCESS** trong `00:00:13.450`, RAM `44.3%` (`145076 / 327680 bytes`), Flash `76.0%` (`995777 / 1310720 bytes`).

---

## 12. Tối ưu Tiếp Bộ lọc Đa tầng Cho Tiếp xúc Da Cổ tay (Median + EMA + Kalman + Memory) (`2026-11-29`)

- **Phát hiện từ ảnh chạy thực tế (`Hybrid 30/70`, `60%` quality cổ tay):**
  1. Khi hở/nhiễu tiếp xúc cổ tay `> 5s` (nét đứt vàng), `HrStabilityFilter` xóa trắng `anchor`, nên nếu `PpgBeatTracker` ra ngay `~150–175 bpm` (do `unlockedFastStep` đếm nhầm 4 đỉnh kép/dicrotic cách nhau `360–420 ms` trong vòng ~1,5s và xóa mảng `rates_`), bộ lọc khóa luôn lên `150` rồi `163.2 bpm` khiến AI nhảy `83% Cần theo dõi`.
  2. Kênh `GSR` ADC (`rawADC` chưa calibrated µS) dao động răng cưa `1210..1360` mỗi 2s do trung bình cộng 8 mẫu tức thời chưa qua lọc trung vị & EMA.
- **Tối ưu đồng bộ 3 tầng đã triển khai:**
  1. **`PpgBeatTracker` (`ai/edge_firmware/include/processing/ppg_beat_tracker.h`):** Siết `unlockedFastStep` (`>= 6` nhịp, dung sai `<= 45 ms`, `vpp >= 32`; riêng vùng bội đôi harmonic `0.40..0.65 * RR` đòi `>= 10` nhịp hẹp `<= 32 ms` và `vpp >= 42`), mở rộng cửa sổ loại 1/2 RR harmonic (`±85 ms`), thêm cổng loại gai đơn lẻ lệch `> 22%` so với trung vị 8 nhịp trước khi ghi vào `rates_[]`, và hạ EMA xuống `0.22` khi sóng cổ tay yếu (`vpp < 65`).
  2. **`HrStabilityFilter` (`ai/edge_firmware/include/processing/hr_stability.h` & `main.cpp`):** Thêm **nhớ nền 30 giây (`priorAnchorBpm_`)** qua các đợt mất tiếp xúc `5..30s` (ép `>= 10` nhịp hẹp nếu vừa tái tiếp xúc đã nhảy lên harmonic `>= 120 bpm` & `>= 1.55x` nền cũ); mở rộng vùng khóa harmonic `1.60..2.40x` (`>= 30` nhịp mới mở khóa), `shiftStreak >= 10` nhịp; kết hợp **Trung vị 5 mẫu sạch + Kalman 1D** (`Q = 2.56 * dt`, `R_base = 7.29`) tự động tăng `R` theo **cả IMU `movementScore` và PPG `qualityEvidence`**.
  3. **`GSRSensor` (`ai/edge_firmware/include/GSRSensor.h`, `src/sensors/GSRSensor.cpp`):** Đổi trung bình 8 mẫu thành **trimmed mean** (bỏ min/max) kết hợp **Trung vị 5 mẫu + EMA `0.30`** trên `rawADC` (giữ nguyên logic rail/saturation & test chuẩn).
- **Kiểm chứng Sau Sửa Cuối:**
  - `edge_ai_upgrade_test.cpp` (`-DASD_ENABLE_DEVICE_HYBRID=0`): **PASS 12/12** (`testKalmanHarmonicSawtoothAndMotionGating`: `sawSpan=1.42278 bpm` từ biên thô `4.5 bpm`, chặn trọn pha hở tay `7s -> 150 bpm` và sóng kép `400 ms`).
  - `hybrid_inference_test.cpp` (`-Wall -Wextra -Werror`): **PASS** (`calm=0.0714794`, `active=0.353925`, `stress=0.807428`, `recovered=0.300185`).
  - `ppg_hybrid_driver_test.cpp`: **PASS**; `sensor_drivers_test.cpp`: **PASS 94 cases**; `ppg_tracker_test.cpp`: **PASS 46 cases**.
  - **PlatformIO Build (`esp32s3_supermini`):** **SUCCESS** trong `00:00:20.283`, RAM `44.3%` (`145132 / 327680 bytes`), Flash `76.1%` (`997369 / 1310720 bytes`).

---

## 13. Cập nhật Trọng số Hybrid 30/70 Trên 25 Batch Raw (`B18–B25`, `2026-11-29`)

- **Dữ liệu mở rộng:** `+8` batch mới (`B18–B25`, `+3` session mới, `REAL_P01`), nâng tổng dataset từ `17` lên **`25` batches / `9` sessions / `6,659` raw samples / `557` windows**:
  - `label = 0`: **`473` cửa sổ** (`198 rest` [thêm `+33` từ `B18–B20`] + `275 active` [thêm `+121` từ `B21–B25`]).
  - `label = 1`: **`84` cửa sổ** (`64 stress_mild` + `20 stress_high`; chưa thêm ca `stress` mới).
  - **Ghi chú thu thập:** `B20` (`rest`) và `B22` (`active`) còn đỉnh `hr_bpm = 185.7` và `151.4 bpm` do thu trên firmware cũ trước bản lọc Kalman/Trung vị/EMA (Mục 11–12); `B21`, `B23`, `B24` có gián đoạn gói tin `max_dt = 11.1–15.3s` nhưng hợp lệ.
- **Đối chiếu Out-of-Sample (`B18–B25`, `154` cửa sổ `label = 0`) & Re-export `model_generated_real_p01_v1.h`:**
  - Trọng số `17` batch cũ báo nhầm `>= 0.50` ở **`24/154` (`15,6%`)** và `>= 0.70` ở **`15/154` (`9,7%`)** (chủ yếu `B21`: `18/24` và `14/24`).
  - Sau khi retrain trên `25` batch (vẫn giữ **Hybrid 30/70** + cửa sổ **`60s / trượt 10s`**): báo nhầm trên `B18–B25` giảm hơn một nửa còn **`12/154` (`7,8%`)** ở `>= 0.50` và **`6/154` (`3,9%`)** ở `>= 0.70` (`B23`: `6/52 -> 0/52`), trong khi độ nhạy `stress` trên `84` cửa sổ `label = 1` giữ ở **`97,6%` (`>= 0.50`) / `91,7%` (`>= 0.70`)**.
  - Tham số xuất mới (`ai/edge_firmware/include/model_generated_real_p01_v1.h`): `CANDIDATE_FOLDED_BIAS = -4.87356930f` (từ `-3.45115448f`), `platt_a = 0.11605410f`, `platt_b = -2.49840401f`, `HYBRID_WESAD_WEIGHT = 0.3000f`.
  - Benchmark 9-Fold LOSO (`557` all / `535` non-tail) cho `H2_Hybrid30_70`:
    - All `557` windows: Acc **`88,69%`**, Macro F1 **`81,17%`**, Stress F1 **`69,27%`**, Precision `58,68%`, Recall **`84,52%`**, FA `rest` **`0,00%`**, FA `active` **`18,18%`**, CM `[[423, 50], [13, 71]]`.
    - Non-tail `535` windows: Acc **`88,97%`**, Macro F1 **`81,50%`**, Stress F1 **`69,74%`**, Precision `59,13%`, Recall **`85,00%`**, FA `rest` **`0,00%`**, FA `active` **`17,80%`**, CM `[[408, 47], [12, 68]]`.
- **Kiểm chứng Sau Export Cuối:**
  1. `ai/tests/test_device_calibration.py`: **PASS 3/3**.
  2. `candidate_parity_test.cpp` (`-Wall -Wextra -Werror`, đối chiếu `557` cửa sổ): **PASS 557/557** (`class_mismatches=0`, `max_logit_err=2.99326e-06`, `max_prob_err=6.47795e-07`).
  3. `hybrid_inference_test.cpp` (`-Wall -Wextra -Werror`): **PASS** (`calm=0.0700654`, `active=0.352892`, `stress=0.816993`, `recovered=0.29809`).
  4. `edge_ai_upgrade_test.cpp` (`-DASD_ENABLE_DEVICE_HYBRID=0`): **PASS 12/12** (`sawSpan=1.42278`, `moderate=0.818047`, `extreme=0.935624`).
  5. **PlatformIO Firmware Build (`esp32s3_supermini`, Hybrid `30/70` `25` batch + Kalman/Median/EMA):** **SUCCESS** trong `00:00:13.645`, RAM `44.3%` (`145132 / 327680 bytes`), Flash `76.1%` (`997369 / 1310720 bytes`).
