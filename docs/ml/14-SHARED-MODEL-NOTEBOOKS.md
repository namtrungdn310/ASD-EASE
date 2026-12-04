# Notebook 07–10: huấn luyện, kiểm định và hiệu năng ứng viên

Thực hiện **02/12/2026**. Đã chạy tuần tự **44 code cell**, lưu đầy đủ output trong notebook. Không thay model, HR/Kalman, ngưỡng hoặc luồng trên ESP/backend/frontend.

**Kết luận: ứng viên chưa được chấp nhận thay production.** Extra Trees nhận stress tốt trên WESAD giữ lại, nhưng bỏ sót cửa sổ stress duy nhất của THCS và còn báo nhầm khoảng 20% trên tập gộp. Không chỉnh ngưỡng theo test để làm đẹp kết quả.

## 1. Mở notebook theo thứ tự

| Notebook | Đã chạy | Nội dung |
|---|---:|---|
| [07 — Dữ liệu và giao thức](../../ai/notebooks/07-shared-data-and-training-protocol.ipynb) | 5 cell | Hash nguồn, bộ chia, 32 cột, missing, năm fold theo nhóm và phân bố train |
| [08 — Huấn luyện và validation](../../ai/notebooks/08-shared-model-training-validation.ipynb) | 29 cell | 16 cấu hình/80 fit theo fold; chốt một cấu hình mỗi họ, calibration, validation và khóa lựa chọn |
| [09 — Test và hiệu năng](../../ai/notebooks/09-shared-locked-test-and-performance.ipynb) | 7 cell | Đánh giá khóa, từng nguồn/người, confusion/calibration, bootstrap theo nhóm, benchmark host |
| [10 — Parity C++ và tốc độ](../../ai/notebooks/10-shared-native-parity-and-latency.ipynb) | 3 cell | Export riêng model đã khóa, compile thật, kiểm Python/C++ và giảm overhead thread Python |

VS Code: mở notebook, chọn kernel Python của `.venv`. Output đã có sẵn; chạy lại từ cell đầu nếu cần. Notebook 01–06 giữ nguyên để đối chiếu lịch sử, không chạy chúng để ghi đè production trong quy trình mới.

Dependencies nghiên cứu ở `ai/requirements-notebooks.txt`, gồm **XGBoost3.4.1** và **CatBoost1.2.10** đã cài trong `.venv`. Không thêm hai thư viện này vào runtime backend hoặc ESP. Phiên bản NumPy/scikit-learn/joblib thực tế được ghi trong plan.

## 2. Giao thức học và chọn model

Đầu vào là [bộ chia đã khóa](13-GROUPED-TRAIN-VAL-TEST.md): train2.441, validation740, test673. Chỉ 32 cột feature đi vào model; người/phiên/nguồn/nhãn không đi vào X.

### Train và OOF

- 5 fold `StratifiedGroupKFold` trên **train**. Nhóm là thành phần liên thông người/phiên/lượt, không phải dòng cửa sổ. Mỗi dòng được dự đoán ngoài fold đúng một lần.
- Mỗi fold fit riêng `SimpleImputer(median, keep_empty_features=True, add_indicator=True)`; LR thêm `StandardScaler`. Không fit preprocessing trên validation/test.
- Trọng số người: căn bậc hai của số dòng trung bình/số dòng người đó, giới hạn0,5–3 trước cân bằng lớp. Cân bằng lớp tính trong fold train rồi chuẩn hóa trọng số trung bình1. Giới hạn này tác động **huấn luyện**, không chặn live hoặc loại dữ liệu khó.
- HGB tắt early stopping chia dòng ngẫu nhiên. XGBoost/CatBoost dùng số vòng đã định, không nhận eval_set validation/test trong fit fold.
- 16 cấu hình: Dummy1, Logistic4, DecisionTree2, RandomForest2, ExtraTrees1, HGB2, XGBoost2, CatBoost2. Số cây/độ sâu nhỏ, CPU2thread, seed20261202.
- Chọn ngưỡng trong khoảng0,10–0,90, bước0,02 bằng **OOF train**. Chọn tham số mỗi họ cũng chỉ bằng train OOF. Điểm OOF đã tham gia lựa chọn, không gọi là ước lượng cuối không thiên lệch.

### Calibration và validation

Fit model từng họ trên train đầy đủ. Thử sigmoid/Platt một chiều trên logit dự đoán OOF train; không fit bằng nhãn validation/test. Không dùng điểm calibration ngay trên dữ liệu vừa fit sigmoid để tuyên bố ngoài mẫu.

Sigmoid phải có slope dương; ánh xạ cả ngưỡng và xác suất để giữ nguyên điểm vận hành đã chọn từ train. Validation chọn raw hoặc sigmoid theo log-loss/Brier. Với Extra Trees lần này, **raw được chọn**; không ép calibration khi validation không cải thiện.

Tiêu chí chọn ứng viên: **balanced accuracy theo người rồi cân bằng nguồn**, tiếp theo F2 stress, macro F1, log-loss và chi phí khi chất lượng bằng nhau. Mục đích là tránh nhiều cửa sổ WESAD/P01 lấn át dữ liệu thiết bị. Không khẳng định đây là model tốt nhất cho mọi tiêu chí; XGBoost có F1 gộp validation tốt hơn, Extra Trees thắng theo tiêu chí nguồn/người và recall đã khóa.

Ghi `selection.lock.json` gồm hash plan, model, ngưỡng và bằng chứng validation. Test chỉ mở sau bước này. Không refit hoặc chọn lại ứng viên sau khi xem test.

## 3. Kết quả validation

| Ứng viên mỗi họ | BA cân bằng nguồn/người | Macro F1 gộp | Recall stress | Báo nhầm trên không stress | Brier |
|---|---:|---:|---:|---:|---:|
| **ExtraTrees64/depth5** | **82,77%** | 81,43% | **91,25%** | 21,80% | 0,1323 |
| XGBoost96/depth3 | 79,83% | **86,19%** | 84,17% | 10,60% | 0,0809 |
| HGB80/leaf7 | 79,29% | 85,78% | 84,17% | 11,20% | 0,0795 |
| CatBoost120/depth3 | 77,49% | 85,37% | 80,42% | 9,60% | 0,0850 |
| Logistic C0,03 | 75,42% | 84,44% | 80,83% | 11,20% | 0,1029 |
| RandomForest64/depth4 | 74,00% | 81,19% | 82,08% | 16,80% | 0,1138 |
| DecisionTree depth3 | 70,00% | 75,50% | 55,00% | 7,40% | 0,1770 |
| Dummy prior | 50,00% | 40,32% | 0,00% | 0,00% | 0,2228 |

Khóa **`extra_d5`**, 64cây, depth≤5, leaf≥10, ngưỡng **0,44**. Đây là ngưỡng model offline mới, **chưa thay ngưỡng trên hệ thống**. Không dùng kết quả test để chuyển sang XGBoost hoặc hạ ngưỡng.

## 4. Test giữ lại — cần đọc tách nguồn

| Chỉ số | Gộp673 cửa sổ | WESAD633 | THCS40 |
|---|---:|---:|---:|
| Accuracy | 85,14% | 84,99% | 87,50% |
| Balanced accuracy theo lớp | 89,08% | 88,89% | **44,87%** |
| Macro F1 | 83,87% | 84,05% | 46,67% |
| Recall stress | 98,46% (192/195) | 98,97% (192/194) | **0% (0/1)** |
| Báo nhầm trên không stress | 20,29% (97/478) | 21,18% (93/439) | 10,26% (4/39) |
| Brier | 0,1322 | 0,1331 | 0,1181 |

Confusion gộp `[[381,97],[3,192]]`, thứ tự nhãn0/1. Precision stress gộp **66,44%**, PR-AUC **0,8725**; ECE10bin khoảng **0,2036**. Xác suất chưa đủ bằng chứng là độ tin cậy chính xác trên người thật; không tự chia mức nghiêm trọng theo số xác suất.

**Accuracy87,5% của THCS không chứng minh nhận được stress:** model bỏ sót mẫu stress duy nhất. Lượt đó có nhãn stress nhẹ theo ghi chú thực nghiệm, còn model học nhị phân từ nguồn thí nghiệm khác; đây là giới hạn cần kiểm tra, chưa thể kết luận nguyên nhân chỉ từ một lượt. Không sửa nhãn, loại lượt hoặc ép dự đoán khớp sau khi xem kết quả.

Bootstrap1.000 lượt theo recording-component, trong từng nguồn, có **5 nhóm độc lập** ở test. Khoảng95% mô tả: BA82,67–97,98%, stressF1 69,81–96,63%, báo nhầm2,10–33,01%. Ít nhóm và stress THCS đơn lẻ nên không xem khoảng này là bảo đảm độ chính xác quần thể. Không bootstrap từng cửa sổ chồng lấn như độc lập.

WESAD/dữ liệu cũ từng được phân tích, nên đây là đánh giá hồi cứu. Test hiện đã được xem: vòng chỉnh sửa model tiếp theo phải ghi rõ điều đó và dùng thêm một tập giữ lại mới để có kết luận cuối.

## 5. Hiệu năng và parity

| Bài đo | Kết quả | Giới hạn |
|---|---|---|
| Python sklearn, n_jobs2 | median15,33ms, p95 17,25ms | CPU laptop; gồm preprocessing/sigmoid/overhead |
| Bản copy n_jobs1 | median5,15ms, p95 6,63ms | Không sửa model đã khóa; sai số xác suất≤1,12e−16 |
| C++ standalone, compile g++15.2/O2 | trung bình **1,30µs/vector**,100.000 vòng | CPU laptop; không phải ESP hoặc end-to-end |
| Python/C++ trên1.253 vector | **0 khác lớp**, max error8,89e−16 | 740validation+512vector tổng hợp+1trống; không dùng test chọn lại model |
| Điểm cắt float32 | **3.828 kiểm tra biên đạt** | Giữ quyết định so float32input/doublethreshold của sklearn |
| Bảng readonly của compiler host | **63.172B ≈61,69KiB** | Không đồng nghĩa peakRAM/flashlayout trên ESP |

Forest có2.616node, tối đa320 phép so nhánh/vector. C++ tái hiện imputer/indicator/leaf probabilities, có thể dùng sigmoid khi artifact chọn nó. Chỉ export vào thư mục model local, không ghi header production.

**Chưa port/kiểm toàn bộ extractor32feature trên ESP.** Không đưa trọng số32feature vào pipeline36feature hiện tại. Chưa đo độ trễ lấy mẫu→AI→MQTT→WebSocket→FE, peakheap/stack hoặc phần cứng thật trong bước này.

## 6. Chạy lại và kiểm tra

```powershell
.\.venv\Scripts\python.exe -m pip install -r ai/requirements-notebooks.txt
.\.venv\Scripts\python.exe scripts/run_notebook_cells.py ai/notebooks/07-shared-data-and-training-protocol.ipynb ai/notebooks/08-shared-model-training-validation.ipynb ai/notebooks/09-shared-locked-test-and-performance.ipynb ai/notebooks/10-shared-native-parity-and-latency.ipynb
.\.venv\Scripts\python.exe scripts/audit_shared_stress_study.py
```

Runner dùng đúng Python đang gọi, mỗi notebook một kernel, chạy từng cell và lưu output sau cell. Lỗi sẽ được lưu rồi dừng; không bỏ qua lỗi để tiếp tục. Cache đã kiểm hash được dùng khi chạy lại; sau khóa không train lại ứng viên. Không đổi recipe rồi ghi đè run cũ.

Artifact localignored: `ai/models/shared-stress-study-v1/`, gồm plan, OOF/fold report, model8finalist, validation, selection lock, test/access log, uncertainty/resources, native candidate, recipe đóng băng và audit. `review_decision.json` ghi **NOT_ACCEPTED_FOR_PRODUCTION**.

**82 test mục tiêu đạt**, gồm66test dữ liệu/chia tập/parity trước đó,14test học/calibration/khóa test và2test exportnative. Đã kiểm cả44cell không có error, execution_count đúng thứ tự, hash raw gốc không đổi. Không xác nhận CI remote hoặc độ đúng phần cứng từ những test này.

Nguồn phương pháp chính thức: [Pipeline và tránh leakage](https://scikit-learn.org/stable/common_pitfalls.html#data-leakage), [StratifiedGroupKFold](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.StratifiedGroupKFold.html), [calibration](https://scikit-learn.org/stable/modules/calibration.html), [tham số XGBoost](https://xgboost.readthedocs.io/en/stable/parameter.html), [CatBoostClassifier](https://catboost.ai/docs/en/concepts/python-reference_catboostclassifier).

## 7. Việc tiếp theo

**Cập nhật:** [notebook11 đã hoàn tất chẩn đoán](15-DEVICE-TRANSFER-DIAGNOSIS.md). Có dấu hiệu lệch bối cảnh baseline GSR và model tận dụng độ phủ HR; chưa sửa model/nhãn. Hồi quy cũng phát hiện giới hạn đồng hạng số thực trong chọn ngưỡng v1; ngưỡng Extra Trees thực tế vẫn0,44 khi kiểm bằng phép tính chính xác. Bộ chọn ổn định đã chuẩn bị riêng cho v2, không sửa recipe v1 sau test.

Ưu tiên rà soát chuyển miền **GSR ADC–µS/chỉ số tương đối**, mức stress trong nhãn và độ đại diện của dữ liệu người thật. Thu thêm nhiều người có cả hai trạng thái và giữ một đợt mới riêng trước khi đánh giá. Vòng điều chỉnh tiếp theo được phát triển bằng train/validation; test hiện tại dùng làm phân tích hồi cứu, không tiếp tục quảng bá là test chưa xem.

Khi có ứng viên đạt bằng chứng thực địa tốt hơn: mới kiểm toàn bộ feature/C++/export, đo ESP và so với model đang chạy trước khi quyết định thay production. Tăng tốc inference đã làm không tự khắc phục việc bỏ sót stress ở THCS.
