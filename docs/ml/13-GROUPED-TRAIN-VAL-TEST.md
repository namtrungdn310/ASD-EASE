# Chia train / validation / test theo người và phiên

Ngày chốt: **02/12/2026**. Đầu vào là [bộ ứng viên 32 feature](12-SHARED-FEATURE-DATASET.md), không phải CSV 36 feature lịch sử. **Đã chia và kiểm tra; chưa huấn luyện hoặc thay model trên ESP.**

## 1. Kết quả

| Tập | Cửa sổ | Tỷ lệ toàn bộ | Không stress | Stress | Vai trò |
|---|---:|---:|---:|---:|---|
| Train | **2.441** | **63,34%** | 1.798 | 643 | Học model và preprocessing |
| Validation | **740** | **19,20%** | 500 | 240 | Chọn cấu hình/ngưỡng bằng quy trình đã chốt |
| Test | **673** | **17,46%** | 478 | 195 | Đánh giá cuối sau khi khóa cấu hình |
| Tổng | **3.854** | **100%** | **2.776** | **1.078** | Không bỏ hoặc nhân bản dòng |

Không ép đúng 60/20/20 theo số cửa sổ bằng cách cắt một người thành nhiều tập. Với số người/phiên và mục tiêu giữ THCS làm kiểm tra thực địa, tỷ lệ trên là phương án gần mục tiêu trong giao thức đã chọn. Không khẳng định đây là tỷ lệ tối ưu cho mọi bài toán hoặc chắc chắn cho điểm cao nhất.

| Nguồn | Train | Validation | Test |
|---|---:|---:|---:|
| WESAD | 1.854 cửa sổ / **9 người** | 620 / **3 người** | 633 / **3 người** |
| REAL cũ | 587 / P01 + P03 | 120 / P02 | 0 |
| THCS12 | 0 | 0 | **40 / đủ 12 người** |

Trung xác nhận REAL_P01/P02/P03 **không trùng** với 12 người THCS. Xác nhận này được ghi trong file local có hash trỏ đúng manifest nguồn; không suy danh tính từ giới tính, bệnh hoặc feature. Các mã trong mỗi nhóm được coi là mã riêng theo xác nhận trước đó.

P01 đã tham gia model cũ nên tiếp tục nằm train; P03 có một đoạn ngắn được giữ trong train. P02 làm validation từ thiết bị thật. THCS là đợt thực địa riêng, giữ toàn bộ ở test để không học từ chính những người cần kiểm tra.

## 2. Cách chống rò dữ liệu

### Một người hoặc một phiên chỉ thuộc một tập

Không dùng `train_test_split` ngẫu nhiên trên cửa sổ. Tạo các nhóm liên thông theo **người, phiên và lượt/điều kiện**. Ví dụ A và B chung phiên1, B có thêm phiên2 thì toàn bộ cả hai người và hai phiên cùng nhóm. Không dùng khóa ghép `người+phiên` rồi coi các khóa đó độc lập.

Dữ liệu hiện có **20 nhóm liên thông**: 15 người WESAD, 3 người REAL và 2 phiên THCS. Hai phiên THCS lần lượt chứa 9 người và 3 người; đều ở test. Các cửa sổ chồng lấn, đuôi và trạng thái baseline quá khứ cùng người/phiên không đi sang tập khác.

Kiểm tra bổ sung khoảng timestamp trên cùng recording: đổi mã người hoặc lượt không được dùng để che việc cùng khoảng raw xuất hiện ở hai tập. Clock của WESAD và thiết bị được phân biệt theo nguồn; không so timestamp monotonic của các recording độc lập như cùng một đồng hồ.

### Chọn phân bổ bằng số lượng, không bằng điểm model

WESAD giữ đúng 9/3/3 người. Script xét 100.100 cách phân bổ hợp lệ, chọn phương án gần tỷ lệ 60/20/20 theo số cửa sổ từng nhãn của WESAD và toàn bộ dữ liệu. Vai trò các nhóm thiết bị đã cố định trước; seed **20261202** chỉ giải quyết thứ tự/tình huống đồng hạng.

Không đọc feature, ECG, lỗi dự đoán hay xác suất khi chọn tập. Chưa fit model để thử nhiều seed rồi giữ seed có điểm test đẹp. Phân bố nhãn được dùng để cân bằng tập; đó không phải học đáp án test vào model.

### Không học preprocessing trên validation/test

- Bộ chia chỉ sao chép giá trị feature. Giữ nguyên ô trống, gap, cửa sổ ngắn và nhãn đã xác nhận; không nội suy hoặc cân bằng bằng cách nhân bản dòng.
- `X.csv` **chỉ có 32 cột feature**; `y.csv` chỉ có nhãn. Người/phiên/nguồn/ID nằm trong `windows.jsonl`, không lẫn vào ma trận model.
- Chưa fit scaler, imputer, chọn feature, PCA, calibration hoặc model. Khi train, mọi phép học từ dữ liệu phải fit trên train; trong cross-validation phải fit lại bên trong từng fold train theo nhóm.
- Validation dùng để chọn cấu hình. Test không dùng chọn feature, early stopping, chỉnh ngưỡng hoặc chọn checkpoint. Sau khi xem kết quả test mà còn sửa cấu hình theo kết quả đó, test phải được coi là tập đã dùng để phát triển.
- Baseline GSR hiện tại là trạng thái causal cố định công thức theo luồng người/phiên, không dùng label hoặc toàn bộ bản ghi tương lai. Cả luồng đó được giữ cùng tập. Không tính một trung vị toàn dataset rồi dùng chung cho train/test.

Nguyên tắc tách theo nhóm và fit preprocessing trên train tham khảo tài liệu chính thức [cross-validation cho dữ liệu có nhóm](https://scikit-learn.org/stable/modules/cross_validation.html#cross-validation-iterators-for-grouped-data) và [tránh data leakage](https://scikit-learn.org/stable/common_pitfalls.html#data-leakage).

## 3. Bằng chứng kiểm tra và giới hạn

Kiểm tra tự động trên bộ thật:

- **0** ID cửa sổ, người, phiên, lượt hoặc khoảng raw chồng lấn giữa các tập.
- Đủ **3.854 dòng**, mỗi dòng thuộc đúng một tập; mỗi tập có cả hai nhãn.
- Feature và nhãn được sao chép nguyên từ bộ nguồn; không thay giá trị thiếu bằng số giả.
- Có hash input/output/recipe và bản đóng băng giao thức. Tái chạy cùng nguồn cho cùng kết quả; nguồn/recipe thay đổi phải chọn thư mục mới.

**THCS test chỉ có một cửa sổ stress của một người**, còn lại 39 cửa sổ không stress. Không thể dùng riêng tập này để khẳng định độ tổng quát stress theo người hoặc các mức nghiêm trọng. Khi đánh giá phải báo riêng WESAD, THCS, từng nhãn và số người; không chỉ đưa một accuracy gộp để che giới hạn.

**Dữ liệu từng được phân tích:** WESAD và một phần dữ liệu thật đã xuất hiện trong các bước phát triển/benchmark trước. Lần chia này kiểm soát rò dữ liệu cho các lần fit mới, không xóa được việc dữ liệu từng được xem hoặc model cũ từng dùng nó. Không gọi kết quả sắp tới là đánh giá tiền cứu trên dữ liệu hoàn toàn mới. Muốn có bằng chứng cuối mạnh hơn cần một đợt người/phiên mới được giữ riêng trước khi đo điểm.

Việc chia tập cũng không chứng minh GSR ADC đã tương đương µS hoặc projection 1 Hz đã đủ để chuyển model sang thiết bị. Những vấn đề đó cần đánh giá ở bước sau; không đổi luồng live để làm tập đánh giá đẹp hơn.

## 4. File và cách chạy lại

```text
ai/data/processed/shared-stress/grouped-split-v1/
  train/         X.csv, y.csv, windows.jsonl
  validation/    X.csv, y.csv, windows.jsonl
  test/          X.csv, y.csv, windows.jsonl
  manifest.json
  parent_manifest.json
  contract.json
  identity_confirmation.json
  grouped_split.py
  split_shared_features.py
```

Các dòng X/y/metadata cùng chỉ số tương ứng nhau. Không sort riêng X hoặc y. ID cửa sổ ở metadata để đối chiếu nguồn; thông tin mã người không được đưa vào feature. File dữ liệu/xác nhận local đều bị Git bỏ qua; manifest nguồn cũ giữ nguyên trạng thái tại lúc tạo, manifest chia tập nằm ở thư mục mới.

Code: [grouped_split.py](../../ai/src/feature_extraction/grouped_split.py), [split_shared_features.py](../../scripts/split_shared_features.py), [test_grouped_split.py](../../ai/tests/test_grouped_split.py).

Tại root repo:

```powershell
.\.venv\Scripts\python.exe scripts/split_shared_features.py
.\.venv\Scripts\python.exe scripts/split_shared_features.py --verify-only
Push-Location ai
..\.venv\Scripts\python.exe -m pytest -q tests/test_grouped_split.py tests/test_shared_projection.py tests/test_edge_feature_parity.py tests/test_feature_extraction.py tests/test_dataset_annotations.py tests/test_rebuild_device_dataset.py
Pop-Location
```

**66 test đạt**, gồm 9 test chia tập mới và 57 test projection/parity/feature/annotation/rebuild hiện có. Test mới cố tình phá tách biệt người/phiên/raw, bỏ hoặc lặp cửa sổ, sửa nguồn/đầu ra và đưa metadata sai để xác nhận bộ kiểm từ chối. Đã tạo bộ thật, tái chạy, verify hash và đối chiếu độc lập từng giá trị X/y với bộ nguồn: tất cả được giữ nguyên, đủ 3.854 dòng. Raw gốc và manifest feature nguồn không đổi.

Các test dùng dữ liệu tổng hợp, không phụ thuộc file người thật. Chưa train, chưa flash và chưa xác nhận CI remote trong bước chia tập.

## 5. Bước tiếp theo

**Cập nhật 02/12/2026:** đã huấn luyện và mở test sau khi khóa lựa chọn trong [notebook07–10](14-SHARED-MODEL-NOTEBOOKS.md). Test này hiện đã được xem và được ghi nhận là đánh giá hồi cứu; không đổi model/ngưỡng theo điểm test. Câu mô tả quy trình dưới đây là giao thức đã áp dụng, không phải trạng thái test còn đóng hiện tại.

Huấn luyện baseline/ứng viên trên **train đã khóa**, dùng Pipeline để fit imputer/scaler trong fold train theo người/phiên; chọn model và ngưỡng bằng validation. Giữ test đóng đến khi chốt toàn bộ cấu hình. So sánh độ nhạy stress, báo nhầm, calibration, độ phủ và latency; báo theo nguồn/người, không chỉ accuracy. Model hiện tại trên ESP tiếp tục giữ nguyên cho tới khi ứng viên có bằng chứng tốt hơn và đạt kiểm export/parity.
