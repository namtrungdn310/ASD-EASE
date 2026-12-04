# So sánh và chọn LR hoặc Extra Trees cho shared32

Ngày03/12/2026. Nhánh `feature/shared-model-selection`, xuất phát từ `51a90f7` của bản lifecycle3 đã kiểm CI. Trung cho phép so sánh, chọn và áp dụng model tốt hơn; đồng bộ các luồng đã chốt. Không sửa dữ liệu/nhãn hay recipe và bằng chứng notebook07–14.

## Điều cần khắc phục trong so sánh cũ

Notebook14 cho LR điểm gộp cao hơn trong một lượt nested3×3 nhưng dùng trọng số `1/(số dòng người × số dòng lớp)`, khác công thức của bản final Extra Trees. Chưa thể gắn chênh lệch đó cho hai artifact chạy thực. Lượt này giữ cùng trọng số sqrt/cân bằng lớp hiện có cho cả hai và dùng cùng fold để so cặp.

Dữ liệu hiện có:3.854 cửa sổ/32 feature; WESAD3.107, REAL707, THCS40;30 mã người nhưng chỉ20 thành phần liên thông người/phiên. THCS chỉ có1 cửa sổ stress và2 nhóm độc lập bảo thủ. Không coi số cửa sổ chồng lấn là số người độc lập, không tạo nhãn nghiêm trọng từ xác suất.

## Giao thức khóa trước khi chạy

- Dùng toàn bộ dữ liệu đã chuẩn hóa. Mỗi repeat có5 outer fold theo nhóm; bên trong outer train có3 inner fold, cùng split cho LR/Extra Trees. Ba repeat với seed20261203/04/05. Không chia ngẫu nhiên từng dòng.
- Fit imputer/scaler/trọng số chỉ trên training của từng fold. LR cần scaler; forest không cần. Input cùng32 feature, không đưa mã người/nguồn/nhãn vào model.
- Hai họ có cùng số ứng viên: LR C0,03/0,3/3/10; Extra Trees32-depth4-leaf8,64-depth5-leaf10,96-depth7-leaf5,128-depth8-leaf10. Giữ preprocessing/seed/CPU budget nhất quán. Không đổi grid sau khi xem kết quả.
- Chọn cấu hình/ngưỡng chỉ bằng inner OOF. Ngưỡng0,10–0,90 bước0,02 và thêm0,50. Rank chính: balanced accuracy trung bình từng người rồi cân bằng nguồn; phụ: stressF2, macroF1, Brier. Dùng ranking phân số có thứ tự ổn định cho ngưỡng. Xác suất raw cho cả hai, không thêm calibration/hệ số để ép vượt80%/90%.
- Outer held không chọn hyperparameter/ngưỡng hoặc fit bất kỳ preprocessing nào. Báo cáo mỗi repeat/nguồn/người, accuracy/F1/recall/báo nhầm/Brier; ghép cặp theo cùng người/nhóm. Bootstrap theo20 nhóm, không bootstrap cửa sổ độc lập.
- Đánh giá thêm policy đã khóa80/90–65/85 trên các cửa sổ cùng recording/segment theo thời gian;2 inference cách nhau10s mới tính sự kiện Cao. Đây là replay policy offline, không thay nghiệm thu wear/contact trên ESP và không có nhãn stress ba mức.
- Chọn họ theo mean outer balanced accuracy cân bằng người/nguồn. Nếu chênh lệch tuyệt đối≤1 điểm phần trăm, ưu tiên họ có footprint/số phép tính thấp hơn (LR), báo rõ đây là chọn theo chất lượng gần nhau và chi phí chứ không phải thắng có ý nghĩa thống kê. Nếu hơn1 điểm, chọn họ có điểm cao hơn. Confidence interval luôn được báo, không gọi kết quả hồi cứu là test độc lập mới.
- Sau khi khóa họ: chọn cấu hình/ngưỡng cuối bằng grouped OOF5fold trên toàn bộ dữ liệu, fit artifact mới bằng toàn bộ dữ liệu. Không dùng accuracy trên dữ liệu vừa fit để quảng bá bản final. Kiểm thêm replay policy và trạng thái cảnh báo, giữ nguyên ngưỡng nghiệp vụ.

## Export và tích hợp

1. Lưu run mới, hash input/recipe/selection/model. Notebook15 chạy từng cell để xem comparison; notebook16 chốt/refit/export/parity.
2. C++ export đúng imputer, missing indicators và scaler/coef nếu LR hoặc bảng forest nếu Extra Trees. So Python–C++ trên dữ liệu hiện có và probe missing/extreme, biên classifier/policy. Không lượng tử hóa nếu chưa chứng minh lợi ích.
3. Gắn model active qua manifest/interface chung; giữ artifact Extra Trees cũ nguyên byte để rollback. Phiên bản firmware/model mới, threshold nhị phân từ manifest; không hardcode0,44 vào caller mới.
4. Giữ feature32, pipeline ESP→MQTT→BE→WS→FE, raw và label lineage. Warmup60s, stride10s, grace5200ms, HR3s/15s, đổi người/ACK, pendingHIGH10s, cooldown và các ngưỡng không đổi.
5. Update audit/check/parity và model metadata; lịch sử vẫn giữ phiên bản cũ, không viết lại kết quả cũ. FE dùng lifecycle/tier, không tự chọn model theo xác suất.
6. Chạy BE/AI/FE/native/integration và sáu build. Nạp ESP chỉ khi có cổng/cáp thật, không giả kết quả sinh học hoặc timing ESP từ host. `npm run dev` không tự nạp.

## Tài liệu phương pháp

- [Nested cross-validation](https://scikit-learn.org/stable/auto_examples/model_selection/plot_nested_cross_validation_iris.html).
- [Chia tập theo nhóm](https://scikit-learn.org/stable/modules/cross_validation.html#cross-validation-iterators-for-grouped-data).
- [Ý nghĩa calibration xác suất](https://scikit-learn.org/stable/modules/calibration.html).

## Nhật ký

- Điểm xuất phát: working tree chỉ có file cá nhân chưa tracked; không đưa vào commit. Đã kiểm số lượng3.854/20 nhóm từ loader hiện tại.
- Đang triển khai giao thức/tests trước chạy benchmark. Kết quả và quyết định sẽ lưu tài liệu20 riêng, không sửa bảng lịch sử.
- Đã chạy đủ 15 fold ngoài, khóa chọn Logistic Regression và chạy notebook16 fit/export/parity. [Báo cáo kết quả](20-LR-EXTRATREES-SELECTION.md). Giao thức/tiêu chí phía trên được giữ nguyên; bổ sung build thứ bảy `esp32s3_shared_v1` để kiểm rollback forest qua cùng lifecycle.
