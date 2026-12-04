# Nhật ký triển khai nhóm 2–9

Ngày bắt đầu: 02/12/2026. Trung yêu cầu triển khai toàn bộ nhóm 2–9, hoàn tất và kiểm chứng mọi phần có thể thực hiện trên máy trước bàn giao. Nhánh tích hợp: `feature/system-completion`; giữ toàn bộ thay đổi local trước đó, không reset/stash-drop hoặc tự push dev/main.

## Mốc mới nhất — Notebook 13 ngày 02/12/2026

**Yêu cầu mới nhất của Trung về mã người:** thu bổ sung tự chọn/nhập mã bằng khung gán nhãn hiện có, không bắt buộc REAL_P04 hoặc một dãy mã mới. Cùng người giữ mã cũ, người khác có mã riêng để chia tập đúng. Đã đọc `DataLabelModal.tsx`: giao diện/API hiện không có điều kiện ép bắt đầu P04. Metadata P04 trong recipe/plan/notebook13 là ghi chú lịch sử đã bị thay thế, không sửa nguồn/model đã khóa chỉ để đổi ghi chú đó. Bước tiếp theo vẫn là nối32feature và kiểm toàn pipeline trước khi nạp ESP; lượt xác nhận yêu cầu này chỉ cập nhật tài liệu, chưa triển khai firmware.

**Điều chỉnh theo Trung:** tiếp tục dùng toàn bộ dữ liệu hiện có; chưa tổ chức đợt thu mới. Khi thu sau, chọn/nhập mã trong khung hiện có và giữ nguyên danh tính người REAL_P01–P03 và THCS001–012. Không chặn huấn luyện/export/tích hợp vì chưa có người mới. Không sửa JSON `prospective_study_v2.json` đã nằm trong hash thí nghiệm v2; yêu cầu nhập mã mới nhất lưu tại docs17 và đoạn trên.

Đã chạy6codecell `ai/notebooks/13-final-all-data-refit-and-export.ipynb`. Module/run riêng `ai/src/models/final_refit.py` / ignored `ai/models/shared-stress-study-final-refit-v1`. Fit một lần toàn3.854cửa sổ: WESAD3.107(15mã), REAL707(3), THCS40(12); nhãn0/1=2.776/1.078. Dùng nguyên cấu hình A32/ExtraTrees64/depth5/leaf10, xác suất raw/ngưỡng0,44 đã chọn; không thêm calibration/search/ngưỡng theo test, không oversample/đổi nhãn. Final imputer có7indicator thiếu từ7feature HR,32đầu vào→39giá trị nội bộ. Cây fit đủ mọi dòng bằng trọng số người/lớp đã dùng; suy luận1luồng.

Model `shared_stress_all15_wesad_refit_v1`, SHA `41ac57b18d37b5c2fbc7015604650b34167f8da2b530e5e13f26fea47d87cb90`; khóa refit SHA `927dbd755fcd58e14225d04630d0c58cb21f215c51b491a95a4d91ebf5998272`. Trạng thái ALL_CURRENT_DATA_FITTED_NOT_DEPLOYED. Bản mới đã học cả673dòng test lịch sử; không còn test độc lập cho bản refit. Không in điểm train hoặc gắn điểm test của model cũ cho artifact mới. Đây là fit cuối sau lựa chọn, không chia lại hoặc phủ nhận lịch sử test đã xem. Các file/báo cáo lịch sử giữ nguyên.

Export evaluator C++ riêng trong `native/`, compile g++15.2/C++17. So3.854vector có sẵn+513probe số học=4.367vector,0khác lớp,maxerror1,08e−15,4.137kiểm điểm cắt đạt.2.822node/64cây,bảng host68.140B≈66,54KiB; hostC++1,18µs/vector(100k),Pythonmedian5,68/p95 7,34ms(200). Các con số là parity và hiệu năng host, không phải accuracy stress hoặc độ trễ/heap ESP. Probe không dùng train. Header32feature chưa chép vào production36feature.

106test ML mục tiêu đạt (98 trước+8refit), `scripts/audit_final_refit.py` PASS; notebook07–13 tổng139codecell,45hash nguồn/split/v1/processing/production khớp. Không flash/commit/push/CI remote; model production vẫn hybrid36feature/HR/Kalman giữ nguyên. Xem `docs/ml/17-FINAL-ALL-DATA-REFIT.md`. **Bước tiếp theo là kiểm/nối toàn pipeline32feature C++ trước tích hợp ESP**, không tổ chức thu12người ở bước kế tiếp. Đánh giá người mới có thể thực hiện sau bằng mã chọn trong khung hiện có; không dùng AI/HR/GSR tự gán nhãn.

## Mốc trước — Notebook 12 ngày 02/12/2026

Đã chạy đủ 80 code cell trong `ai/notebooks/12-development-feature-ablation.ipynb`, lưu output từng cell. Module `ai/src/models/ablation_study_v2.py` và run riêng ignored `ai/models/shared-stress-study-v2-ablation/`; tuyệt đối không sửa source/plan/model v1. So ba nhóm đã khai báo A32/B29/C22, cùng 2.441 train/740 validation và 5 fold theo nhóm, 48 cấu hình CV/24 finalist. Imputer/scaler chỉ học train; calibration/ngưỡng từ OOF train; chọn ngưỡng bằng Fraction ổn định. Test cũ không được dùng để dự đoán/xếp ứng viên trong thí nghiệm này.

Ứng viên phát triển vẫn A32 + `extra_d5`, raw/ngưỡng 0,44. Validation BA cân bằng người/nguồn 82,77%, macro F1 81,43%, recall stress 91,25%, FPR 21,80%. Tốt nhất B29 là CatBoost depth3: BA80,27%, F1gộp86,24% nhưng recall REAL_P02 chỉ29/61 so50/61 của A32. C22 tốt nhất CatBoost depth4: BA71,58%, REAL_P02 recall21/61. Cùng ExtraTrees tại ngưỡng cố định0,5 thì B29 BA80,48% hơn A32 77,53%; nhưng tại ngưỡng train0,38, B29 FPR33,80%. Không kết luận bỏ feature luôn có hại/tốt hoặc chỉnh lại ngưỡng theo validation để làm kết quả đẹp. Validation chỉ3WESAD+1REAL, đã tái sử dụng; chưa chứng minh sửa được chuyển miền/THCS.

Khóa `development-selection.lock.json` SHA `30dd04650f465b45d15177c2f323497775c3118cebd06652305fcc67c1cbd624`, trạng thái DEVELOPMENT_SELECTION_ONLY_NEEDS_NEW_HOLDOUT. Khóa168file OOF/model/validation. Audit độc lập `scripts/audit_ablation_study_v2.py` PASS, kiểm lại fold/OOF/ngưỡng/chọn model/median/scaler/loại cột, giữ45hash nguồn/split/v1/processing/production.98test mục tiêu đạt (92 trước +6ablation); notebook07–12 tổng133codecell. Không flash/commit/push hoặc xác nhận CI remote; HR/Kalman/production hybrid36feature giữ nguyên. Các nhóm2–9 hệ thống vẫn còn việc, không đánh dấu hoàn tất.

Đo host Python một luồng trên bản copy ứng viên: median4,76ms/p95 6,09ms (200lần), chưa đo ESP hoặc độ trễ cả chuỗi. Multi-thread forest có sai khác xác suất2,22e−16/0khác lớp; kiểm bất biến cột bằng copy1luồng cho kết quả bit-exact; so artifact xác suất/metric liên tục tolerance1e−12, số đếm/lớp vẫn exact. Đây là sửa kiểm tra số học, không đổi model hoặc ngưỡng sau khóa. Lượt chạy đầu dừng đúng ở kiểm bit-exact đa luồng; đã sửa phép kiểm, chạy lại80cell từ cache không refit, không còn error.

Xem `docs/ml/16-DEVELOPMENT-FEATURE-ABLATION.md`. **Bước tiếp theo:** chuẩn bị/thu đợt người thật có nhãn độc lập, phiên riêng và phân vai người trước, giữ holdout mới chưa xem. Giao thức `ai/contracts/prospective_study_v2.json` vẫn là đề xuất, hiện0người/0capture mới; không tự tạo dữ liệu để vượt thiếu bằng chứng. Không tiếp tục chọn model trên test THCS đã xem. Nguồn đánh giá nhãn THCS011 chưa có trả lời thì giữ owner_note/unknown, không tự suy thang đo.

## Nguyên tắc

- Bổ sung ghi chú của Trung đã xác nhận: 12 người THCS001–012, ba REAL là bộ cũ. Đã lưu metadata local, sửa batch48 của 011 sang `1/stress_mild`, tách cohort và tái tạo `ai/data/collected/imports/field-annotations-v1/{derived-field,derived-all}`. Không dùng ASD làm nhãn stress. 26 test annotation/rebuild đạt; raw gốc giữ hash. Đợt THCS chỉ 727 snapshot/1 người stress/1 cửa sổ stress ngắn; chưa đủ train/test stress người mới độc lập. Xem `ml/10-FIELD-ANNOTATIONS.md`.

- Đọc cùng `SYSTEM_COMPLETION_PLAN.md` và `AI_REPORT_DATA_INTEGRITY.md`.
- Raw nhiều người đã đóng băng: 15 mã/49 lượt/8.971 snapshot; bộ tái tạo 715 cửa sổ ở `ai/data/collected/imports/8f186d8c7ada/rebuilt-ccb1169d6165/`.
- Không ghi đè canonical/model hoặc dữ liệu người tham gia. Bản chạy hiện tại là đối chứng; chỉ triển khai candidate nếu bằng chứng đạt tiêu chí tổng thể.
- Không tăng ngưỡng, trì hoãn HR hoặc giả xác suất/quality để làm điểm đẹp. Đo độ phủ/độ trễ/báo nhầm cùng độ đúng.
- Không gửi Telegram thật trong kiểm thử. Dùng transport giả hoặc cấu hình test cô lập.
- Không tuyên bố đã đo ESP, nạp firmware, có tham chiếu HR, quyền dataset hoặc CI remote nếu chưa chạy.

## Thứ tự

| Mốc | Nhóm | Trạng thái |
|---|---|---|
| A | 4: thu có nhãn bền, timestamp/idempotency/export | ĐANG TRIỂN KHAI |
| B | 3: đặc tả/replay/parity, metadata phiên bản | ĐÃ KIỂM CÔNG THỨC; SNAPSHOT CŨ CHƯA ĐỦ REPLAY TOÀN BỘ |
| C | 2 + 8: đánh giá theo người/phiên và latency | CHƯA LÀM |
| D | 5 + 6: cảnh báo bền, không đếm gap, giáo viên có scope | CHƯA LÀM |
| E | 7B: raw chống trùng/đối soát, WS, retention/backup | CHƯA LÀM |
| F | 9: frontend/production LAN, hồi quy/soak/handoff | CHƯA LÀM |

## Mốc đã có trước lượt này

Nhóm 1/7A có SQLite v2, TelemetryHistory + Event.snapshot_id, API báo cáo honest. Backend 178 test và frontend 112 test + build đạt. Giao thức chưa có inference ID/cửa sổ/reason, API để null; không tự nối UTC với monotonic. Không dùng baseline này để suy đã nghiệm thu hardware.

## Khi tiếp tục sau compact

1. Kiểm Git/status và đọc nhật ký này, tránh làm lại kiểm kê hoặc mất code local.
2. Cập nhật từng mốc bằng lệnh/kết quả thật, ghi file/giới hạn còn lại.
3. Tiếp tục đến hết phần độc lập. Nếu cần thiết bị/thông tin ngoài, hỏi ngắn và làm phần không phụ thuộc trong lúc chờ; không kết thúc chỉ ở kế hoạch.


## Checkpoint implementation (in progress, not a handoff)

### Notebook 11 — chẩn đoán chuyển miền ngày 02/12/2026

Đã chạy đủ 9 cell trong `ai/notebooks/11-device-transfer-and-error-diagnostics.ipynb`, lưu output/biểu đồ. Module `transfer_diagnostics.py` kiểm nguồn/lock và chỉ phân tích; không train, đổi nhãn hoặc ngưỡng. Replay độc lập 96.146 dòng quan sát khớp, có 64 lần khởi tạo baseline: 15 WESAD đều ở source code0/transient; thiết bị khởi tạo cả trong active/stress, riêng THCS011 lấy mốc2528ADC ngay lượt stress nhẹ. THCS011 có 58/59bin HR, không giây rỗng; GSR2525–2529ADC/std0,8104, prediction0,268624 so ngưỡng0,44. Phân rã exact path: root0,5 +GSR(−0,147408)+availabilityHR(−0,087811)+ACC(−0,042003)+HRvalues(+0,045847)=0,268624, sai số2,22e−16. Đây không phải diễn giải nhân quả hoặc bằng chứng cảm biến hỏng/nhãn sai. Train WESAD HR-coverage median0,8833 ở nonstress và0,6667 ở stress; REAL liên hệ khác. Ghi rõ baseline/missingness/domain/label mismatch là giả thuyết có bằng chứng, còn thiếu raw/contact/calibration/nguồn đánh giá nhãn chuẩn hóa. Đã hỏi thêm nguồn nhãn, hiện chưa giả định câu trả lời.

Hồi quy phát hiện v1 `choose_threshold` có thể bỏ tiêu chí phụ khi điểm chính đồng hạng do thứ tự cộng float theo set. Không sửa recipe/model v1 sau test. Thêm `stable_threshold.py` cho v2, xếp điểm từ số đếm bằng Fraction, ổn định khi đảo người/dòng/lưới. Test v1 kiểm đúng điểm chính bằng tolerance, không tuyên bố tiêu chí phụ ổn định; 3 test mới kiểm đầy đủ v2. Kiểm OOF train của ExtraTrees: cả v1 khóa và cách tính chính xác đều0,44; không áp ngưỡng mới. Giữ nguyên mọi test/model artifact lịch sử.

`ai/contracts/prospective_study_v2.json` đề xuất A32/B29/C22 và pilot mới12người (6development/3validation/3holdout), hiện0người/0capture mới, không tạo dữ liệu giả. Chưa gọi baseline120s là tối ưu hoặc gate live. Ghi mốc nghỉ/nhãn độc lập, một ID/người, phiên mới từng người; oldtest đã xem, không dùng xếp ứng viên tiếp. Bước kế tiếp: notebook12 ablation A/B/C trên train/validation, dùng module/run v2 riêng và bộ chọn ngưỡng chính xác; tuyệt đối không sửa `shared_stress_study.py`/plan/model v1 hoặc score lại model khác trên test cũ để lựa chọn. Nguồn đánh giá nhãn chưa có trả lời thì giữ trạng thái owner_note/unknown, không tự đổi label.

92 test mục tiêu đạt (82 trước +7diagnostics +3stable-threshold); audit 53 code cell trên07–11 PASS, không error, 45 hash nguồn/split/model/processing/production trước/sau khớp. Artifact ignored `ai/models/shared-stress-study-v1/diagnostics-v1/`; xem `docs/ml/15-DEVICE-TRANSFER-DIAGNOSIS.md`. Chưa flash/commit/push hoặc xác nhận CI remote. Production và HR/Kalman giữ nguyên. Các nhóm2–9 hệ thống vẫn còn việc.

### Notebook ML 07–10 và quyết định ứng viên ngày 02/12/2026

Đã chạy 44 code cell và lưu output: notebook 07 kiểm dữ liệu/giao thức (5 cell), 08 train/validation (29), 09 test đã khóa/hiệu năng (7), 10 parity C++/tốc độ (3). `ai/src/models/shared_stress_study.py` quản lý 16 cấu hình thuộc 8 họ, 5 fold theo nhóm chỉ trong train; imputer/scaler fit trong fold, calibration/ngưỡng từ OOF train, khóa lựa chọn bằng validation trước khi mở test. XGBoost 3.4.1 và CatBoost 1.2.10 chỉ thêm vào requirements nghiên cứu.

Chọn `extra_d5`: 64 cây, depth5, leaf10, xác suất raw/ngưỡng 0,44. Validation recall 91,25%, FPR 21,8%; test gộp BA 89,08%, Macro F1 83,87%, recall 98,46%, FPR 20,29%, precision 66,44%. **THCS bỏ sót 1/1 cửa sổ stress và báo nhầm 4/39 cửa sổ không stress.** Quyết định `NOT_ACCEPTED_FOR_PRODUCTION`; không hạ ngưỡng hoặc chọn model khác theo test. Test hiện đã xem, là đánh giá hồi cứu; production giữ hybrid cũ.

`portable_forest.py` export riêng local và compile g++: 1.253 vector validation/tổng hợp/trống, 0 khác lớp, max error 8,89e−16, 3.828 kiểm tra biên đạt. Host C++ trung bình 1,30 µs/vector, bảng readonly 63.172 B; chưa đo ESP. Copy Python n_jobs1 giảm median 15,33 xuống 5,15 ms, không sửa model khóa. 82 test mục tiêu đạt (66 cũ +14 study +2 native). Script `audit_shared_stress_study.py` kiểm 44 cell/hash/fold/lock PASS và lưu recipe chính xác.

Artifact bị Git bỏ qua ở `ai/models/shared-stress-study-v1`; xem `docs/ml/14-SHARED-MODEL-NOTEBOOKS.md`. Chưa commit/push/flash hoặc xác nhận CI remote. Tiếp theo rà soát chuyển miền GSR, nhãn và dữ liệu người thật; bổ sung người có cả hai trạng thái và tập giữ lại mới, trước khi port đủ extractor 32 feature/đo ESP/thay production. Điểm gộp cao chưa chứng minh đạt thực địa. Các nhóm 2–9 hệ thống vẫn còn việc.

### Chia tập ML theo người/phiên ngày 02/12/2026

Trung xác nhận REAL_P01/P02/P03 không trùng THCS12; đã ghi xác nhận local gắn hash manifest nguồn. `grouped_split.py` tạo nhóm liên thông người/phiên/lượt; `split_shared_features.py` xuất X32cột/y/metadata riêng. 20nhóm:15WESAD+3REAL+2phiênTHCS. WESAD9/3/3người; P01/P03train, P02validation, toànTHCStest. Count-only allocation100.100 cách, seed20261202, không dùng feature/điểm model chọn tập. Kết quả train2441(1798/643), validation740(500/240), test673(478/195), thứ tự nhãn0/1; tỷ lệ63,34/19,20/17,46. 0trùng ID/người/phiên/lượt/raw interval giữa tập,0dòng bỏ/nhân bản. 66test đạt(9mới+57hồi quy); đã verify/tái chạy/đối chiếu từng X/y giữ nguyên cả ô trống. Đầu ra ignored `ai/data/processed/shared-stress/grouped-split-v1`, nguồn/recipe đóng băng; raw gốc/feature nguồn/model ESP không đổi. Xem `docs/ml/13-GROUPED-TRAIN-VAL-TEST.md`. Chưa fit preprocessing/train/flash/merge. Lưu ý testTHCS chỉ1cửa sổ stress của1người; dữ liệu lịch sử từng được xem, không gọi đây là kiểm chứng tiền cứu hoàn toàn mới. Tiếp theo Pipeline train-only với CV theo người/phiên, chọn bằngvalidation, giữtestđóng đến chốt cấu hình. Các nhóm2–9 hệ thống chưa được đánh dấu hoàn tất.

### Chuẩn bị projection ML chung ngày 02/12/2026

Đã tạo `shared-stress-1hz-v1` riêng bằng `scripts/prepare_shared_features.py`; xem `docs/ml/12-SHARED-FEATURE-DATASET.md`. 3.854 cửa sổ: WESAD3.107, REAL707, THCS40; 32 thống kê mới riêng cho snapshot1Hz, không phải input của model36feature hiện tại. Giữ14đoạn ngắn/288cửa sổ có gap/5cửa sổ có feature trống; nguồn/rootraw/canonical/model/HR/Kalman không sửa. GSR dùng chỉ số thay đổi tương đối causal, chưa hiệu chuẩn ADC–µS hoặc xác nhận chuyển miền. 57test mục tiêu đạt. Đầu ra localignored `ai/data/processed/shared-stress/shared-stress-1hz-v1`; tái chạy kiểm hash, không ghi đè. Chưa split/train/flash/merge. Bước tiếp: chia theo người/phiên/chống rò cửa sổ, kiểm mất cân bằng THCS chỉ1người stress và quan hệ danh tính REAL–THCS. Các nhóm2–9 hệ thống trước đó vẫn còn việc; không đánh dấu toàn bộ hoàn tất.

### Bổ sung bước 3 ML ngày 02/12/2026

Trung yêu cầu triển khai tới bước3 của quy trình ML mới, chưa train/nạp model. Đã có contract `ai/contracts/edge_features_v1.json`, Python oracle `edge_features.py`, adapter C++ `edge_pipeline.py`, native probe/replay, guard offline `feature_contract.py`, script `check_feature_pipeline.py`. Xem `docs/ml/11-FEATURE-PIPELINE-PARITY.md` cho lệnh/kết quả/giới hạn. 36 cột đã khớp32 fixture +715 buffer probe thật; snapshot probe không phải full multirate replay. WESAD3040 dòng cùng tên cột nhưng khác semantics; chưa gộp CSV train. Đã sửa build Arduino HIGH macro bằng enum HIGH_STRESS, wire/ngưỡng không đổi; stub có HIGH/LOW. Compile esp32s3_supermini PASS, chưa flash. HR/Kalman/model weights/extractors production giữ công thức; chưa xử lý hết các nhóm2–9 trước đó.

- Current branch: feature/system-completion; no commit/push. All prior local changes preserved.
- Capture: durable CaptureRun from TelemetryHistory, label idempotency, timestamp windows; portable hashed export/import API and scripts/capture_exchange.py added. Requires export/import tests and UI subject presets cleanup.
- Teacher: scoped backend teacher cookie, one-use PIN/5 attempts/revocation. Removed dev LAN operator-cookie escalation. Alert persistence, bounded inbox, gap/boot/source handling, delivery states/retry added. 10 targeted backend security/alert/WebSocket tests passed before latest schema changes.
- Raw: JCS rfc8785 0.1.4, atomic files, SQLite dedupe/recovery, timeline/profile checks and Stop reconciliation added. Need exhaustive tests and firmware raw client.
- WS: bounded latest-only queue per client, timeout/shutdown; slow client test passed.
- AI: native pipeline replay harness + Python adapter added, not compiled/tested yet. Metadata sequence/raw/calibrated/policy reason and schema1.3 wired firmware/BE/FE. Sequence preserved across AI reset. MUST verify native tests, serializers, old-schema compatibility and report queries.
- Frontend build passed before final parser change. Full regression pending. Old teacher frontend tests updated but not rerun; a redirected npm test session 73531 may still be running. No real Telegram messages/hardware flash performed.
- IMPORTANT remaining groups: native feature/whole-pipeline parity and latency optimization/benchmark; multisubject LOSO + known-person session evaluation with leakage guard; firmware raw HTTP batching; production LAN/frontend proxy/auth; backup/retention and deployment/e2e/soak; full documentation/handoff. Do not mark groups2-9 complete.
- Latest full backend before test updates:176 passed/3 failed (outdated teacher gap and WS test fixtures). Those were corrected; targeted10passed. Need fresh full suite after all changes.
- Some comments created via Windows Python pipeline have question marks from encoding; audit and correct. No clinical accuracy claim; source raw is1Hz and lacks full multirate/RR/RED/IR replay provenance.
