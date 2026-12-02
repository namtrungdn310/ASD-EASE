# Notebook 12 — So sánh nhóm đặc trưng

Ngày thực hiện: **02/12/2026**. Đã chạy đủ **80 code cell**, lưu output và biểu đồ trong [notebook12](../../ai/notebooks/12-development-feature-ablation.ipynb).

**Kết luận:** chưa có bằng chứng việc bỏ các cột này tạo ra ứng viên tốt hơn theo tiêu chí đã khóa. Giữ **A32 + Extra Trees, ngưỡng0,44** làm ứng viên phát triển. Đây chưa phải model được chấp nhận chạy thật; model production và HR/Kalman giữ nguyên.

## 1. Thử nghiệm làm gì?

Kiểm giả thuyết từ [chẩn đoán chuyển miền](15-DEVICE-TRANSFER-DIAGNOSIS.md), bằng ba nhóm đã khai báo trong `prospective_study_v2.json` trước khi chạy:

| Nhóm | Đầu vào | Mục đích |
|---|---:|---|
| A32 | 32 feature | Mốc giữ nguyên |
| B29 | 29 feature | Bỏ `hr_observed_bins`, `hr_observed_ratio`, `gsr_change_observed_ratio` khỏi X |
| C22 | 22 feature | Bỏ thêm mean/min/max/median/q25/q75/energy của GSR tương đối |

Các thông tin độ phủ vẫn có thể dùng ở metadata/UI. Đây chỉ là bỏ khỏi đầu vào học của hai nhóm thử. Imputer vẫn thêm missing indicator; B/C **không loại bỏ hoàn toàn khả năng model nhận ra thiếu dữ liệu**. Nhóm biến thiên GSR còn lại cũng chưa được chứng minh bất biến theo gain hoặc loại cảm biến.

Không sửa nhãn, công thức feature nguồn, số mẫu hoặc ngưỡng chất lượng live. Không đưa giới tính, chẩn đoán, mã người/phiên vào X. Không tạo người hay lượt đo mới.

## 2. Cách chia và chống rò dữ liệu

- Dùng nguyên **2.441 cửa sổ train**, **740 validation** đã chia theo người/phiên; không chia lại để tăng điểm.
- Ba nhóm dùng cùng **5 fold** liên thông người/phiên/lượt; mỗi dòng train có đúng một dự đoán ngoài fold (OOF).
- Imputer/scaler/model fit bằng phần train của từng fold; trọng số người/lớp cũng chỉ tính ở phần đó.
- **16 cấu hình ×3 nhóm =48 cấu hình CV**. Mỗi nhóm chốt một cấu hình cho từng họ bằng OOF train, tạo **24 finalist validation**.
- Ngưỡng chọn từ OOF train. Sigmoid cũng fit từ OOF train; validation chỉ chọn raw/sigmoid theo log-loss, giữ nguyên quyết định lớp bằng ánh xạ ngưỡng.
- Tiêu chí xếp hạng: balanced accuracy cân bằng từng người/từng nguồn → stress F2 → macro F1 → log-loss → ước lượng tài nguyên. Ba điểm đầu tính bằng phân số từ số đếm để xử lý đồng hạng ổn định.

**Không dự đoán/chấm ứng viên trên test cũ.** Bộ test đó đã xem ở notebook09–11; không còn là phép thử mới để tiếp tục chọn model. Validation hiện cũng đã được dùng phát triển nhiều lần, không phải bằng chứng độc lập cuối cùng.

Validation gồm3người WESAD và **1người thiết bị REAL_P02**. Nhiều cửa sổ chồng lấn không biến một người thành nhiều người độc lập. Điểm dưới đây chưa chứng minh xử lý được stress nhẹ ngoài thực địa.

## 3. Kết quả validation

Mỗi dòng là finalist tốt nhất của nhóm theo đúng tiêu chí đã khai báo; không chọn theo F1 gộp sau khi nhìn kết quả.

| Nhóm | Model | Ngưỡng | BA cân bằng người/nguồn | Macro F1 gộp | Recall stress gộp | Báo nhầm gộp | Recall stress REAL_P02 |
|---|---|---:|---:|---:|---:|---:|---:|
| **A32** | **Extra Trees64/depth5/leaf10** | **0,44** | **82,77%** | 81,43% | **91,25%** | 21,80% | **50/61 =81,97%** |
| B29 | CatBoost120/depth3 | 0,40 | 80,27% | **86,24%** | 85,00% | 11,00% | 29/61 =47,54% |
| C22 | CatBoost180/depth4 | 0,52 | 71,58% | 84,62% | 71,67% | **5,40%** | 21/61 =34,43% |

B29 có F1 gộp/Brier tốt hơn A32, nhưng độ nhạy trên REAL_P02 giảm mạnh. Nếu chỉ nhìn điểm gộp, lợi thế của WESAD sẽ che phần yếu trên thiết bị. Tiêu chí cân bằng nguồn/người giữ A32; không đổi sang tiêu chí khác sau khi xem điểm.

A32 vẫn bỏ sót21/240 cửa sổ stress và báo nhầm109/500 cửa sổ không stress. Riêng REAL_P02 bỏ sót11/61, báo nhầm14/59. Vì vậy không gọi đây là kết quả hoàn chỉnh hoặc đã khắc phục chuyển miền.

### Cùng Extra Trees, chỉ thay nhóm feature

Giữ64cây/depth5/leaf10 ở cả ba nhóm. Nhờ so cả ngưỡng cố định0,5 và ngưỡng chọn từ train, có thể thấy tác động feature khác với tác động đổi điểm vận hành.

| Nhóm | BA tại0,5 | Recall tại0,5 | Báo nhầm tại0,5 | Ngưỡng train | BA tại ngưỡng train | Recall | Báo nhầm |
|---|---:|---:|---:|---:|---:|---:|---:|
| A32 | 77,53% | 75,83% | 14,00% | 0,44 | **82,77%** | 91,25% | 21,80% |
| B29 | **80,48%** | **81,25%** | 16,60% | 0,38 | 72,77% | **97,08%** | 33,80% |
| C22 | 68,94% | 74,17% | **11,80%** | 0,48 | 68,89% | 78,75% | **14,40%** |

B29 có lợi ở điểm vận hành0,5 nhưng không giữ lợi thế khi áp ngưỡng đã chọn trên train; recall cao đi kèm báo nhầm cao. Điều này chưa chứng minh bỏ feature là vô ích, cũng chưa đủ để thay A32. Không chỉnh lại ngưỡng theo validation hoặc test để ép ra kết luận có lợi.

C22 yếu hơn rõ trên REAL_P02 trong thí nghiệm này. Chưa có cơ sở bỏ toàn bộ nhóm mức GSR khỏi phương án chính. Baseline khác bối cảnh, cảm biến khác gain/đơn vị, độ phủ HR và nhãn thực địa vẫn cần kiểm chứng riêng.

## 4. Tốc độ và trạng thái triển khai

Ứng viên A32 được đo bằng bản copy Python một luồng, gồm chọn cột/imputer/model,200lần sau warmup:

- Median **4,76ms**, p95 **6,09ms** trên laptop ở lượt đo này.
- Bảng readonly ước lượng **62,19KiB**,320phép so nhánh/vector; là ước lượng cấu trúc, chưa phải RAM/flash/latency ESP đã đo.
- Chưa export/nạp ứng viên v2 hoặc thay pipeline36feature production. Không dùng tốc độ host để khẳng định độ trễ ESP→FE.

Kiểm tra số học phát hiện phép cộng xác suất cây đa luồng có sai khác2,22e−16 giữa hai lần predict cùng đầu vào, **0khác lớp**. Đã kiểm bất biến các cột bị loại bằng bản copy một luồng để so khớp từng bit; so với artifact đa luồng dùng tolerance1e−12 cho xác suất/metric liên tục, vẫn kiểm lớp và số đếm khớp chính xác. Không sửa model/ngưỡng để vượt kiểm tra này.

Trạng thái khóa: **`DEVELOPMENT_SELECTION_ONLY_NEEDS_NEW_HOLDOUT`**. Mô hình production vẫn là `wesad_v1_plus_real_p01_hybrid30_70`.

## 5. File và cách kiểm tra

| File | Vai trò |
|---|---|
| [ablation_study_v2.py](../../ai/src/models/ablation_study_v2.py) | Quản lý run A/B/C riêng, train/validation, ngưỡng chính xác, lựa chọn và khóa bằng chứng |
| [notebook12](../../ai/notebooks/12-development-feature-ablation.ipynb) |80cell đã chạy, bảng từng cấu hình, đồ thị, kết quả từng nguồn/người và đo tốc độ |
| [test_ablation_study_v2.py](../../ai/tests/test_ablation_study_v2.py) |6test về cột, fold, cấm test cũ, cấu hình, missing và tính toàn vẹn |
| [audit_ablation_study_v2.py](../../scripts/audit_ablation_study_v2.py) | Kiểm độc lập fold, OOF/ngưỡng, median/scaler chỉ học train, artifact và quyết định lựa chọn |
| [create_ablation_notebook.py](../../scripts/create_ablation_notebook.py) | Tạo notebook lần đầu, từ chối ghi đè output đã có |

Artifact local bị Git bỏ qua: `ai/models/shared-stress-study-v2-ablation/`. Có plan/recipe/fold đã đóng băng,48OOF,24model+validation, `development-selection.lock.json`, `development_summary.json`, biểu đồ và `validation-audit.json`. Không commit capture hoặc model local theo tài liệu này.

```powershell
.\.venv\Scripts\python.exe scripts/run_notebook_cells.py ai/notebooks/12-development-feature-ablation.ipynb
.\.venv\Scripts\python.exe scripts/audit_ablation_study_v2.py
Push-Location ai
..\.venv\Scripts\python.exe -m pytest -q tests/test_ablation_study_v2.py
Pop-Location
```

Tái chạy dùng cache khớp hash, không fit thêm sau khóa. Thay source/công thức/search space cần run phiên bản khác; không ghi đè recipe đã chạy. Notebook dùng Python từ `.venv`, lưu output sau từng cell.

**Đã kiểm:**98test mục tiêu đạt; audit80cell PASS;168file bằng chứng đã khóa;45hash nguồn/split/v1/processing/production trước và sau khớp. Tổng notebook07–12 có133codecell đã chạy. Audit toàn vẹn không thay cho kiểm chứng độ đúng trên người mới. Chưa push/CI remote/flash phần này.

## 6. Bước tiếp theo

**Cập nhật theo yêu cầu của Trung:** tiếp tục dùng toàn bộ dữ liệu hiện có, chưa tổ chức thu mới. [Notebook13 đã fit bản cuối](17-FINAL-ALL-DATA-REFIT.md) sau khi chốt cấu hình/ngưỡng, giữ nguyên toàn bộ đánh giá lịch sử. Bước kế tiếp là kiểm/nối pipeline32feature C++ trước tích hợp ESP. Không cần thu thêm để thực hiện phần mềm này.

Giao thức thu mới ở bước trước được giữ như đề xuất cho **kiểm chứng về sau**, không còn là việc bắt buộc trước tích hợp. Khi thu bổ sung, tự chọn/nhập mã người trong khung hiện có, không bắt buộc từ REAL_P04; giữ một mã/người, phiên và khoảng đánh giá nhãn độc lập, phân vai theo người trước khi đánh giá. Hiện không có người/capture mới được tạo trong các notebook này. Model refit đã học cả test lịch sử, nên không dùng lại test đó để tuyên bố độ chính xác độc lập của bản mới.
