# Thử cửa sổ phụ 20 giây để hỗ trợ hạ mức

Ngày chạy: 05/12/2026. **Kết luận: chưa áp dụng.** Model chính vẫn là `shared_lr_all15_wesad_v2`; không sửa hoặc nạp firmware.

## Phương án được thử

- Giữ đường lên mức của model 60 giây và các ngưỡng 80/90–65/85.
- Huấn luyện Logistic Regression riêng trên 20 giây cuối, cập nhật mỗi 10 giây. Không đưa feature ngắn vào model 60 giây.
- Khi policy chính đang mức cao, hai kết quả phụ liên tiếp ≤65% tạo đề nghị hồi phục. Chỉ ghi đề nghị để đánh giá; chưa sửa trạng thái, xác suất, bộ đếm hay chuông thực tế.
- Giữ baseline điện da nhân quả của nguồn; không tính lại baseline theo cửa sổ ngắn. HR thiếu vẫn thiếu.

Notebook đã chạy từng code cell: [18-short-window-recovery-study.ipynb](../../ai/notebooks/18-short-window-recovery-study.ipynb).

## Dữ liệu và cách chia

3.854 cửa sổ gốc; 3.849 đủ hỗ trợ 20 giây, 5 cửa sổ ngắn/không đủ được loại khỏi phần model phụ. Dùng ba lần chia, mỗi lần năm fold giống checkpoint nghiên cứu model chính. Mỗi fold kiểm không trùng nhóm người, chủ sở hữu và khoảng dữ liệu train/held-out. Imputer, scaler và trọng số học từ train của chính fold đó.

C=0,3 và điều kiện hai kết quả ≤65% được cố định trước phép thử. Đây là nghiên cứu hồi cứu trên dữ liệu đã từng được phân tích; không phải tập kiểm tra độc lập mới.

## Kết quả trên các cửa sổ đang mức cao

“Đề nghị hạ đúng” dưới đây nghĩa là cửa sổ có nhãn **không stress**. “Đề nghị hạ nhầm” nghĩa là cửa sổ có nhãn **stress**. Nhãn này không mô tả mức nghiêm trọng hoặc thời điểm bắt đầu hồi phục sinh lý.

| Lần chia | Nguồn | Không stress: đề nghị hạ / đang cao | Stress: đề nghị hạ nhầm / đang cao |
|---|---|---:|---:|
| 20261203 | WESAD | 6/43 · 14,0% | 36/484 · 7,4% |
| 20261204 | WESAD | 6/39 · 15,4% | 41/578 · 7,1% |
| 20261205 | WESAD | 10/85 · 11,8% | 36/598 · 6,0% |
| 20261203 | REAL_P01–P03 | 11/112 · 9,8% | 0/87 · 0% |
| 20261204 | REAL_P01–P03 | 9/124 · 7,3% | 0/90 · 0% |
| 20261205 | REAL_P01–P03 | 14/142 · 9,9% | 8/142 · 5,6% |

THCS có lần lượt 0/0/2 cửa sổ không stress đang mức cao, không cửa sổ stress đang cao; không đủ trường hợp để kết luận về khả năng hạ mức trên nhóm này. Hai cửa sổ đó không có đề nghị hạ.

Đây là số cửa sổ chồng lấn, không phải số người hoặc các phép đo độc lập. Không cộng ba lần chia thành một tập kiểm tra lớn hơn.

## Quyết định

Phương án chưa đạt cả hiệu quả lẫn điều kiện sàng lọc đặt trước cho phép thử: cải thiện ít nhất 20% cửa sổ không stress đang cao ở nhóm có đủ số lượng, và tỷ lệ đề nghị hạ trong cửa sổ stress đang cao không vượt 2%. Các mốc này là tiêu chí thử nghiệm, không phải một tiêu chuẩn chung.

Đề nghị hồi phục còn xuất hiện trong các đợt mang nhãn stress. Chưa chạy máy trạng thái thay thế, nên chưa thể khẳng định số cảnh báo thực sự bị bỏ lỡ hoặc độ trễ hồi phục được rút ngắn bao nhiêu. Không sửa ngưỡng sau khi xem kết quả để biến phép thử thành đạt.

**Giữ nguyên hệ thống hiện tại.** Cửa sổ phụ cũng không tự sửa xác suất thô 99–100% của model 60 giây; đó vẫn là đầu ra riêng. Muốn sử dụng đề nghị hồi phục cần thiết kế và kiểm riêng cách kết hợp hai đầu ra, tránh trạng thái giảm rồi tăng lại vì cửa sổ chính còn dữ liệu cũ.

## Kiểm tra và tái hiện

- 6 kiểm thử riêng đạt: tính nhân quả, HR thiếu, khoảng trống, đổi đoạn, chuỗi xác nhận và giữ nguyên điểm model chính.
- Notebook: 4 code cell đã chạy, gồm 15 lượt fit/held-out.
- Hash model chính, header firmware, logic cửa sổ/ngưỡng và dữ liệu nguồn giữ nguyên.
- Kết quả local: `ai/models/shared-stress-study-recovery20-v1/results.json`; không đưa dữ liệu/model vào Git.
- Mã thử: [recovery_window_study.py](../../ai/src/models/recovery_window_study.py); quy tắc đặt trước: [recovery_window_20s_v1.json](../../ai/contracts/recovery_window_20s_v1.json).
