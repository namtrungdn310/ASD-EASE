# Thử giảm bão hòa xác suất bằng spline cho gia tốc

Ngày chạy: 05/12/2026. **Đã chạy xong notebook và kiểm thử riêng; chưa thay model hoặc nạp ESP.** Kết luận: `DO_NOT_PROMOTE`.

## Mục tiêu

Xác suất phản ánh được thay đổi của dữ liệu thay vì thường xuyên gần 99–100%. Không yêu cầu hồi phục nhanh hơn, không tự giảm xác suất theo thời gian, không hạ mức chỉ vì HR giảm. Ưu tiên giữ khả năng lên mức hiện tại.

Giữ cửa sổ 60 giây, bước cập nhật 10 giây và các mốc 80/90–65/85. Không thay HR/Kalman, cảm biến, nhãn, dữ liệu nguồn hoặc chính sách cảnh báo. Model đang chạy vẫn là `shared_lr_all15_wesad_v2`.

## Phép thử đã thực hiện

- Giữ nguyên công thức và thứ tự 32 feature. Chín cột ACC được biến đổi bằng spline bậc hai trước khi đưa vào Logistic Regression; không cho gia tốc thô đi vòng qua spline.
- HR, GSR và các cờ thiếu tiếp tục đi vào phần tuyến tính. Imputer, cờ thiếu, điểm nối spline, scaler và trọng số chỉ học trên train của từng fold.
- Spline dùng điểm nối theo phân vị và ngoại suy hằng ngoài miền học. Điều này chặn việc đóng góp của chính nhánh ACC tăng vô hạn khi vượt miền đã học; không bảo đảm toàn bộ xác suất hết bão hòa vì các nhánh khác vẫn đóng góp.
- Sáu cấu hình khai báo trước: 3/5 điểm nối × C=0,03/0,3/3. Không thêm cấu hình hoặc nới điều kiện sau khi xem kết quả.
- Trong inner CV, ưu tiên cấu hình giữ chất lượng, tỷ lệ vượt 80/90% và lần đầu vượt ngưỡng; sau đó mới chọn theo số nhận nhầm ≥99% và Brier trên thiết bị. Nếu không có cấu hình đủ điều kiện, ghi rõ ứng viên không đủ điều kiện và vẫn chấm để thấy giới hạn. Chỉ 1/15 outer fold tìm được ứng viên qua bộ điều kiện ở inner CV.

Đây là ứng viên model ngoại tuyến, **chưa phải máy trạng thái chỉ sử dụng cho chiều xuống**. Kết quả dưới đây không chứng minh rằng lấy xác suất thấp hơn của hai model sẽ an toàn.

## Chia dữ liệu và chống rò rỉ

3.854 cửa sổ, 20 nhóm liên thông theo người/quyền sở hữu phiên. Ba lần chia × năm outer fold, ba inner fold trong train mỗi outer fold. Dùng đúng held indices và dự đoán baseline đã khóa, đối chiếu hash X, nhãn và thứ tự bản ghi với kế hoạch gốc.

Mọi split đều kiểm không trùng người/nhóm, quyền sở hữu và khoảng raw giữa train với held-out. Ngưỡng lớp dùng cho điểm nghiên cứu được chọn bằng inner CV; ngưỡng ứng dụng 80/90% không thay đổi.

Dữ liệu đã từng được phân tích nên đây là **nghiên cứu hồi cứu**, không phải tập test độc lập mới. Các cửa sổ có chồng lấn, ba lần chia dùng lại cùng dữ liệu. Baseline OOF là model học trong từng fold, không phải model refit toàn bộ được đem chấm lại trên tập train của nó.

## Kết quả

“Nhận nhầm ≥99%” bên dưới nghĩa là cửa sổ DEVICE có nhãn không stress nhưng model đưa xác suất ≥99%. Chỉ số này không đo số người hoặc thời gian hồi phục sinh lý.

| Lần chia | Balanced accuracy theo người/nguồn: gốc → spline | Nhận nhầm ≥99%: gốc → spline | Brier DEVICE: gốc → spline, thấp hơn tốt hơn |
|---|---:|---:|---:|
| 20261203 | 80,84% → 83,99% | 71 → 73 | 0,2769 → 0,2420 |
| 20261204 | 82,57% → 85,62% | 77 → 65 | 0,2825 → 0,2543 |
| 20261205 | 83,91% → 80,53% | 78 → 63 | 0,2789 → 0,2958 |

Số nhận nhầm ≥99% giảm 15,6% và 19,2% ở hai lần chia, nhưng tăng 2,8% ở lần còn lại. Brier phản ánh chất lượng dự đoán xác suất tổng thể, không phải riêng độ hiệu chỉnh.

**Khả năng lên mức không được giữ:** trên 150 cửa sổ mang nhãn stress REAL_P01–P03:

| Lần chia | Tỷ lệ vượt 80%: gốc → spline | Tỷ lệ vượt 90%: gốc → spline |
|---|---:|---:|
| 20261203 | 61,33% → 60,67% | 58,00% → 57,33% |
| 20261204 | 62,00% → 59,33% | 60,00% → 56,00% |
| 20261205 | 94,67% → 63,33% | 92,67% → 54,00% |

Ở lần chia 20261205, chỉ 26/35 đoạn mà baseline từng vượt 90% giữ được lần vượt đầu trong giới hạn chậm tối đa 10 giây. Hai lần chia còn lại đạt 29/30 và 30/33. Đây là mốc vượt ngưỡng trong đoạn đã gán nhãn, không phải thời điểm bắt đầu stress được đo độc lập.

Ngay trong nhóm dự đoán ≥99% của REAL_P01–P03, tỷ lệ cửa sổ thật sự mang nhãn stress cũng không cải thiện ổn định. Ở lần chia 20261205, tỷ lệ này giảm từ 62,32% xuống 42,20%. Vì vậy, ít kết quả 99% hơn chưa đồng nghĩa kết quả còn lại đáng tin hơn.

THCS chỉ có một cửa sổ stress, không đủ để kết luận về khả năng lên mức/hồi phục riêng của nhóm này.

## Quyết định

**Không đưa bản spline này vào hệ thống hiện tại.** Điểm phân loại trung bình tăng trong hai lần chia nhưng không đáp ứng đồng thời mục tiêu giảm bão hòa sai và giữ đường lên. Suy giảm khả năng vượt 90% ở lần chia thứ ba là rõ rệt, không chỉ do thiếu một ít so với mốc giảm nhận nhầm 20% đặt trước.

Không giới hạn xác suất bằng tay, thêm lịch tự giảm, tự động lấy giá trị thấp hơn của hai model hoặc triển khai nhánh hồi phục từ ứng viên chưa đạt. Chưa xuất header, chưa chạy parity/native hoặc nạp ESP cho bản spline vì chưa qua bước chọn phần mềm.

Kết quả này loại ứng viên đã thử; không chứng minh mọi biến thể spline hoặc mọi phương pháp khác đều không thể cải thiện. Dữ liệu hiện tại cũng chưa có mốc hồi phục sinh lý liên tục đủ rõ để khẳng định giảm bao nhiêu giây là đúng.

## File và cách kiểm tra

- [Notebook 20](../../ai/notebooks/20-acc-spline-probability-study.ipynb): sáu code cell đã chạy thật, có bảng phân bố, output từng fold, bảng điểm và quyết định.
- [Quy tắc phép thử](../../ai/contracts/acc_spline_study_v1.json): điều kiện khóa trước khi chạy, không phải tiêu chuẩn y khoa.
- [Mã nghiên cứu](../../ai/src/models/acc_spline_study.py): pipeline, inner selection, split audit, đánh giá ngoài tập huấn luyện và checkpoint có hash.
- [Kiểm thử riêng](../../ai/tests/test_acc_spline_study.py): 7/7 đạt. Kiểm ngoại suy ACC không đi vòng, train-only preprocessing, giữ HR/GSR/cờ thiếu, không chọn điểm đẹp hơn khi mất khả năng lên mức và không nối chuỗi qua khoảng trống.
- Kết quả local: `ai/models/shared-stress-study-acc-spline-v1/results.json`; dữ liệu/model thử được Git bỏ qua theo quy tắc có sẵn.
- Hash model chính, header/policy/feature firmware và dữ liệu nguồn giữ nguyên khi kết thúc phép thử.

Chạy kiểm thử riêng từ root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q ai/tests/test_acc_spline_study.py
```

Mở notebook bằng kernel `.venv` và chạy từng cell nếu cần tái hiện. Checkpoint được dùng lại khi hash và kế hoạch khớp. Không chạy CI toàn hệ thống cho phép thử ngoại tuyến này.
