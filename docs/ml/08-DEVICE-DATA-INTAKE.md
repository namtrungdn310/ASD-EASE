# Tiếp nhận dữ liệu thiết bị nhiều người

Ngày kiểm tra: **02/12/2026**. Thuộc bước **D0** trong [kế hoạch toàn hệ thống](../SYSTEM_COMPLETION_PLAN.md).

## Kết luận

**Đính chính sau ghi chú thực nghiệm 02/12/2026:** 15 ở đây là số **mã trong file**, không xác nhận là 15 người của cùng đợt. Có 12 mã THCS và ba mã REAL cũ; Trung cho biết đợt thực nghiệm đang nói tới không có P01. Ghi chú sửa nhãn/người tham gia và cách đối chiếu ở [bổ sung thực nghiệm](10-FIELD-ANNOTATIONS.md). Các số nhãn phía dưới vẫn mô tả nguồn gốc chưa chỉnh.

Đã nhận `raw_captures.jsonl` tại thư mục gốc. File có **15 mã người đeo**, đúng với thông tin Trung xác nhận mỗi người có mã riêng. Báo cáo `real-p01-v1` đang lưu chỉ ghi nhận phần REAL_P01, không phải toàn bộ file mới.

Đã hoàn thành kiểm kê cấu trúc và tính nhất quán nội bộ. Bước tiếp theo đã tạo bộ raw/nhật ký/CSV đồng bộ ở thư mục riêng và bản đối chứng nguồn/model: xem [kết quả tái tạo](09-DEVICE-DATA-REBUILD.md). Chưa đánh giá lại, huấn luyện, thay model, nạp firmware hay gửi thông báo thật.

## 1. Bản nguồn và bảo toàn dữ liệu

- Dung lượng file: **1.452.993 byte**.
- SHA-256: `8f186d8c7ada53a88076953f86bc86cae9fc9466d7dde5fed872c8d3b590e499`.
- Giữ nguyên file gốc, đã kiểm tra hash không đổi sau kiểm kê.
- Bản chụp nguồn và manifest chi tiết nằm local tại `ai/data/collected/imports/2026-12-02-8f186d8c7ada/`.
- Thư mục nhập và file raw ở root đã được kiểm bằng `git check-ignore`; không đưa dữ liệu người tham gia vào Git.
- Chưa chép đè vào `ai/data/collected/raw_captures.jsonl`, vì CSV và nhật ký hiện tại không cùng bộ.

Manifest local chứa chi tiết theo mã người và đợt; tài liệu này chỉ lưu tổng hợp cần thiết.

## 2. Quy mô và nhãn

| Nội dung | Kết quả |
|---|---:|
| Mã người đeo | 15 |
| Thiết bị | 1 |
| Phiên riêng biệt theo thiết bị + session | 15 |
| Đợt thu | 49 |
| Snapshot cảm biến | 8.971 |
| Đợt nhãn không stress | 42 |
| Đợt nhãn stress | 7 |
| Snapshot nhãn không stress | 7.216 |
| Snapshot nhãn stress | 1.755 |
| Mã người có cả hai nhãn | 2 |
| Mã người chỉ có nhãn không stress | 13 |

Nhãn là metadata gán cho lượt thu, chưa được kiểm chứng độc lập như ground truth sinh lý. Các mã được tính theo dữ liệu ghi nhận; không xác minh danh tính thật trong bước này.

**Cách sử dụng:** giữ toàn bộ nguồn. Hai mã có cả hai nhãn dùng để đánh giá ban đầu về nhận stress; 13 mã chỉ có nhãn không stress có giá trị kiểm báo nhầm trên người khác. Chưa suy ra recall stress trên những người không có ví dụ stress.

Có **hai session chứa nhiều mã người**. Mã phiên không thay thế mã người. Khi tái tạo tiền xử lý và chia tập, cần ranh giới người + thiết bị + phiên + lượt để không mang nền GSR của người trước sang người sau chỉ vì cùng session. Chưa tự sửa mã phiên hoặc nhãn gốc.

## 3. Kiểm tra cấu trúc và timestamp

Đã kiểm: JSON object, khóa lặp, metadata số mẫu/cửa sổ, nhãn/ngữ cảnh, timestamp, giá trị số, miền HR/ADC theo API và trùng lặp.

- Không có dòng JSON lỗi hoặc khóa JSON lặp.
- Không thấy metadata số mẫu, số cửa sổ và mốc đầu/cuối sai so với nội dung.
- Không có batch number lặp, timestamp không tăng trong đợt hoặc mẫu trùng theo thiết bị + session + timestamp.
- Không thấy đợt chồng lấn thời gian trong cùng thiết bị/session.
- Không thấy giá trị số không hữu hạn, nhãn/ngữ cảnh mâu thuẫn hoặc HR/ADC ngoài miền API trong các kiểm tra đã chạy.

| Nội dung về thời gian | Kết quả |
|---|---:|
| Khoảng cách gói trung vị | 1.003 ms |
| Khoảng giữa hai mẫu vượt 2,5 giây | 57 |
| Khoảng mất mẫu lớn nhất | 15.274 ms |
| Đợt có ít nhất 60 mẫu | 35 |
| Đợt ngắn hơn 60 mẫu | 14 |
| Cửa sổ 60 mẫu trải dài hơn 65 giây | 93 |
| Thời gian dài nhất của một cửa sổ 60 mẫu | 91,803 giây |

Nhịp trung vị xác nhận đây là snapshot khoảng 1 Hz, không phải toàn bộ sóng RED/IR hoặc tất cả mẫu ở tốc độ gốc cảm biến.

Theo đúng cách cắt theo số mẫu của code hiện tại, file có **715 cửa sổ**: 573 không stress, 142 stress. Trong đó có **32 cửa sổ đuôi chồng lấn thêm**; 14 đợt ngắn vẫn được cách cắt cũ tính thành cửa sổ. Đây là số lượng đối chiếu format cũ, chưa phải số cửa sổ thời gian chuẩn hoặc ví dụ độc lập đủ điều kiện đánh giá cuối.

Không loại các đoạn thiếu/ngắn khỏi nguồn. Giữ cờ độ phủ, độ dài và khoảng mất mẫu để phục vụ replay, kiểm độ nhạy/phục hồi; không siết đầu vào hệ thống đang hoạt động chỉ vì phát hiện này.

## 4. Giá trị thiếu

| Trường | Số snapshot thiếu | Tỷ lệ |
|---|---:|---:|
| HR | 1.229 | 13,70% |
| Mỗi trục gia tốc | 144 | 1,61% |
| Mỗi trục tốc độ xoay | 144 | 1,61% |
| GSR raw | 0 | 0% |
| GSR delta | 8.971 | 100% |

GSR delta thiếu toàn bộ không đồng nghĩa mất GSR, vì `gsr_raw` vẫn có. Cần kiểm định nghĩa delta và phiên bản firmware khi lập pipeline, không tự điền một dãy số để làm dữ liệu trông đầy đủ.

File hiện không có sóng PPG RED/IR, chuỗi từng nhịp RR hoặc provenance firmware/model/quality đầy đủ cho từng snapshot. Có thể replay pipeline từ những trường đang có; chưa đủ để tái hiện chính xác toàn bộ xử lý PPG, HRV và lịch task trên board.

## 5. Đối chiếu bộ cũ và model

| Nội dung | File raw mới | Bộ/báo cáo cũ |
|---|---:|---:|
| Toàn bộ đợt | 49 | Nhật ký local có 1 |
| Toàn bộ cửa sổ theo cách cắt cũ | 715 | CSV local có 17 dòng dữ liệu |
| Đợt của REAL_P01 | 25 | Báo cáo REAL_P01: 25 |
| Phiên của REAL_P01 | 9 | Báo cáo REAL_P01: 9 |
| Mẫu của REAL_P01 | 6.659 | Báo cáo REAL_P01: 6.659 |
| Cửa sổ của REAL_P01 | 557 | Báo cáo REAL_P01: 557 |

**24 đợt của 14 mã còn lại có `saved_at` sau thời điểm tạo báo cáo đang lưu.** Chưa có bằng chứng từ báo cáo/artifact hiện có rằng model này đã được hiệu chỉnh trên toàn bộ 15 mã.

Tổng số của REAL_P01 khớp là bằng chứng đối chiếu phạm vi, không tự chứng minh dữ liệu huấn luyện giống từng byte hoặc kết quả offline bằng với pipeline ESP sau quy tắc.

Không ghép riêng file raw 49 đợt vào CSV 17 dòng/nhật ký một đợt rồi coi là một bộ đồng bộ. Script calibration hiện yêu cầu ba file khớp nhau; chép raw đúng đường dẫn thôi chưa giải quyết hết điều kiện đó.

## 6. Bước tiếp theo

1. Dùng snapshot đã có hash làm nguồn, giữ bản cũ và model đang hoạt động.
2. Chốt cách phân tách người/phiên và provenance còn thiếu có thể lấy từ Tân. Không yêu cầu thu lại toàn bộ chỉ vì metadata cũ chưa đủ.
3. Tái tạo nhật ký và CSV từ raw ở thư mục xử lý riêng; ghi rõ phiên bản công thức, phần được tái tạo và phần khác bản lúc thu.
4. Lập manifest bộ xử lý, kiểm raw/log/CSV khớp; không ghi đè canonical hoặc report cũ âm thầm.
5. Chốt baseline và dữ liệu replay, rồi theo kế hoạch chín nhóm. Đánh giá theo người và theo phiên đúng mục tiêu.

**Trạng thái sau D0:** đã nhận, bảo toàn nguồn và kiểm kê. Tái tạo riêng và chụp nguồn/model đã hoàn tất ở [bước kế tiếp](09-DEVICE-DATA-REBUILD.md); chưa huấn luyện/đổi model/nạp firmware. Giữ yêu cầu của Trung: ưu tiên nhanh và nhạy, không tự siết thêm điều kiện làm chậm luồng đang chạy.
