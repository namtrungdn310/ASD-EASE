# Tái tạo dữ liệu và chốt bản đối chứng

Ngày thực hiện: **02/12/2026**. Nhánh: `chore/device-dataset-rebuild`.

Đã hoàn thành bước chuẩn bị sau [tiếp nhận dữ liệu](08-DEVICE-DATA-INTAKE.md): tạo bộ raw/nhật ký/CSV đồng bộ trong thư mục riêng, kèm dấu vết từng cửa sổ và bản chụp nguồn/model. Chưa huấn luyện hoặc thay đổi luồng trên thiết bị.

## Kết quả

**Bản này giữ nhãn nguồn chưa chỉnh.** Trung vừa bổ sung ghi chú thực nghiệm và xác nhận P01 không thuộc đợt đang nói tới. Không suy 15 mã là 15 người trong cùng đợt. Xem [đối chiếu và sửa nhãn có phiên bản](10-FIELD-ANNOTATIONS.md); chưa ghi đè bundle này.

| Nội dung | Số lượng |
|---|---:|
| Mã người đeo | 15 |
| Đợt thu / dòng nhật ký | 49 |
| Snapshot cảm biến | 8.971 |
| Cửa sổ / dòng CSV dữ liệu | 715 |
| Cửa sổ không stress / stress | 573 / 142 |
| Cửa sổ ngắn hơn 60 mẫu | 14 |
| Cửa sổ đuôi chồng lấn thêm | 32 |
| Cửa sổ 60 mẫu kéo dài hơn 65 giây | 93 |
| File nguồn/model/công cụ trong bản đối chứng | 54 |

Không bỏ đoạn ngắn, thiếu HR hoặc có khoảng mất gói. Hai mã người có cả hai nhãn; 13 mã chỉ có nhãn không stress. Có hai session dùng chung giữa nhiều mã người; mã nhóm trong bộ mới phân biệt rõ người, phiên và lượt thu.

## File được tạo

Thư mục local, đã kiểm tra bị Git bỏ qua:

```text
ai/data/collected/imports/8f186d8c7ada/rebuilt-ccb1169d6165/
├── raw_captures.jsonl
├── captures_log.jsonl
├── device_dataset.csv
├── window_manifest.jsonl
├── dataset_manifest.json
└── baseline/
```

- **Raw:** chép đúng byte nguồn, giữ nguyên 49 lượt và toàn bộ mẫu.
- **Nhật ký:** metadata lấy từ từng lượt raw, giữ batch number, người, phiên, nhãn, ngữ cảnh và thời điểm lưu gốc. Không tạo lại ID hoặc giả thời điểm thu mới.
- **CSV:** 5 cột metadata + 36 đặc trưng theo bộ capture hiện tại. Mỗi dòng nối với raw qua `csv_data_row` và `window_id` trong manifest cửa sổ.
- **Manifest cửa sổ:** chỉ rõ dòng nguồn, khoảng chỉ số mẫu `[lo, hi)`, timestamp đầu/cuối, thời lượng thực, khoảng mất gói, số giá trị thiếu, tỷ lệ HR hợp lệ và cờ ngắn/đuôi chồng lấn. Đây là metadata đánh giá, không phải điều kiện chặn dữ liệu live.
- **Manifest bộ:** số lượng, hash/kích thước từng file, fingerprint công thức, Git HEAD, các thay đổi local khi chụp và giới hạn sử dụng.
- **Baseline:** mã nguồn firmware `include/`, `src/`, PlatformIO config, bộ trích xuất backend, model/report JSON liên quan và chính script tái tạo. Có bản chụp các thay đổi local chưa commit. Không chép `network_config.h`, `.env` hoặc credential.

SHA-256 nguồn:

```text
8f186d8c7ada53a88076953f86bc86cae9fc9466d7dde5fed872c8d3b590e499
```

SHA-256 công thức + nguồn + baseline:

```text
ccb1169d6165f693021ed27571c7ad99aeaaea5885176beabc57cd78aa8ef59b
```

Bản nguồn có Git HEAD `843f743cb9c251b6ee0e421c649ca7107de26a4b` **kèm thay đổi local**, nên HEAD một mình không mô tả hết bản đối chứng. Hash và file trong `baseline/` mới xác định nội dung đã chụp. Chưa xác minh binary đang nạp trên ESP; chưa có baseline độ trễ/độ đúng phần cứng mới trong bước này.

## Công thức và giới hạn

Tên công thức: `capture-60-samples-step-10-per-batch-v1`.

- Tính chuỗi EDA một lần trong từng batch; không mang nền GSR qua người hoặc lượt khác.
- Cắt 60 mẫu, bước 10 mẫu; thêm cửa sổ cuối nếu dư, hoặc giữ một cửa sổ ngắn nếu chưa đủ 60 mẫu. Không resample, nối các batch hoặc sửa timestamp gốc.
- Tái sử dụng đúng `dataset_capture_service.py` đã đóng băng. CSV tái tạo được kiểm đối chiếu với hàm ghi capture hiện tại trên fixture.
- **60 mẫu chưa chắc là 60 giây.** Manifest giữ thời lượng thực để xử lý ở bước đồng nhất đặc trưng sau này. Các cửa sổ chồng lấn không phải những ví dụ độc lập để chia train/test ngẫu nhiên.
- Phép điền thiếu cũ vẫn được giữ để đối chiếu: HR trống toàn cửa sổ cho `hr_mean=75`, nhưng `hr_valid_ratio=0`, `hr_is_valid=0`. **75 này không phải nhịp đo.** Không dùng riêng cột HR để kết luận độ phủ; phải đọc cờ và raw. ADC/trục thiếu cũng theo phép điền của extractor đã chụp.
- Ánh xạ ADC Grove sang miền EDA chưa chứng minh là µS đã hiệu chuẩn. Bộ này chưa chứng minh feature parity với ESP hoặc giống CSV lịch sử Tân đã dùng từng byte.
- Không có RED/IR, chuỗi RR hoặc đủ thông tin firmware/quality lúc thu để tái hiện toàn bộ xử lý trên board.

Không train, chọn ngưỡng, thay Kalman/HR/model, nạp ESP hoặc gửi thông báo thật trong bước này. Giữ nguyên CSV/nhật ký canonical cũ; chưa tự nối bộ mới vào script calibration đang dùng đường dẫn canonical.

## Chạy và kiểm lại

Tại root repo, tạo bộ từ snapshot nguồn đã tiếp nhận:

```powershell
.\.venv\Scripts\python.exe scripts/rebuild_device_dataset.py --input ai/data/collected/imports/2026-12-02-8f186d8c7ada/raw_captures.jsonl
```

Script tạo tên thư mục từ hash nguồn và fingerprint công thức/baseline. Chạy lại cùng nguồn và code/model hiện tại sẽ kiểm bộ đã có, không ghi lại hoặc append. Khi nguồn/công thức/baseline đổi, tên bộ mới cũng đổi; bản cũ được giữ. Với `--output`, phải chọn thư mục mới hoặc bộ có cùng fingerprint; bộ hỏng/khác bị từ chối, không ghi đè.

Kiểm riêng bộ đã chụp, kể cả khi nguồn gốc hoặc model hiện tại thay đổi:

```powershell
.\.venv\Scripts\python.exe scripts/rebuild_device_dataset.py --verify ai/data/collected/imports/8f186d8c7ada/rebuilt-ccb1169d6165
```

Kiểm tra gồm hash từng file và tái tính raw → nhật ký/CSV/manifest bằng extractor đóng băng. Chỉ công bố thư mục đầu ra sau khi bộ tạm đã qua kiểm tra. Hash dùng phát hiện thay đổi, không phải chữ ký xác thực chống sửa toàn bộ bộ dữ liệu.

## Kiểm chứng đã chạy

- 15 test công cụ tái tạo đạt: khớp saver, giữ người/lượt, thiếu/gap/đoạn ngắn, chạy lặp không ghi lại, nguồn sai bị từ chối và nội dung sai bị phát hiện kể cả khi hash manifest được cập nhật.
- 4 test capture backend hiện có đạt.
- Đã chạy tạo và kiểm bộ thật: 49 lượt, 8.971 snapshot, 715 cửa sổ, đủ 15 mã người.
- Đã kiểm chạy lặp không đổi byte/mtime của bộ thật; hash raw gốc, CSV/nhật ký canonical và các model/report JSON cũ không đổi.
- Không có bài thử phần cứng, benchmark chính xác hoặc CI remote mới ở bước này. Lỗi calibration canonical đã ghi ở kế hoạch vẫn chưa được giải quyết bằng cách chép đè dữ liệu.

## Bước sau

Tiếp tục [kế hoạch toàn hệ thống](../SYSTEM_COMPLETION_PLAN.md): 7A lịch sử tối thiểu → báo cáo đúng dữ liệu; phần đánh giá AI và đồng nhất đặc trưng dùng bộ đã chụp này làm nguồn đối chiếu. Chưa chia tập hoặc nhận bộ mới là sẵn sàng huấn luyện cuối cùng.
