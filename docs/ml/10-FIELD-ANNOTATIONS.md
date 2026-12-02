# Bổ sung ghi chú thực nghiệm

Cập nhật ngày **02/12/2026** theo thông tin Trung cung cấp sau kiểm kê nguồn.

## Điều chỉnh cách hiểu bộ dữ liệu

File nguồn có **15 mã**, gồm **12 mã `THCS_HO_NGHINH_001` đến `_012`** và ba mã `REAL_P01`, `REAL_P02`, `REAL_P03`. Số mã không tự chứng minh số người độc lập hoặc số người của một đợt thực nghiệm.

Trung xác nhận đợt đang nói tới **không có P01**. Vì vậy, không gọi toàn bộ 15 mã là 15 người của cùng đợt, hoặc kết luận P01 thuộc nhóm thực nghiệm này. Dữ liệu REAL cũ vẫn được giữ riêng để đối chiếu. Chưa xác minh có người trùng giữa các mã/đợt hay không; không tự hợp nhất hoặc tính họ là các người độc lập khi chia tập.

Các tổng hợp trong tài liệu 08/09 mô tả **nguồn chưa chỉnh nhãn**, không phải thống kê cuối sau ghi chú thực nghiệm.

## Ghi chú cần đưa vào bản xử lý

| Số trong ghi chú | Nội dung | Cách xử lý |
|---|---|---|
| 1–5 | Nam | Metadata do người thu cung cấp; chưa thêm vào feature |
| 6–9 | Nữ | Metadata do người thu cung cấp; chưa thêm vào feature |
| 5 | Người tham gia ASD thực tế theo thông tin Trung | Metadata riêng, không suy stress từ thông tin này |
| 11 | Sửa từ không stress thành stress nhẹ | Sau xác nhận mã: `label=1`, `context=stress_mild` |
| Các số khác | Chưa có thông tin giới tính | Giữ chưa xác định, không đoán từ tên |

Tên người và ghi chú sức khỏe chỉ lưu trong file local bị Git bỏ qua; tài liệu chung dùng số/mã. `stress_mild` là ngữ cảnh được người thu sửa, chưa có nghĩa model đã phân loại được mức nhẹ/vừa/nặng hoặc ASD.

## Đối chiếu mã đã xác nhận

Trung xác nhận **12 người, tính từ `THCS_HO_NGHINH_001`**. Số 11 tương ứng `THCS_HO_NGHINH_011`, có một lượt `batch_number=48`, 59 snapshot. Đã sửa lượt này từ `0/rest` sang `1/stress_mild` trong bản xử lý; số đo không thay đổi. Ba mã REAL được xếp vào bộ cũ, không tính là người của đợt này.

Ghi chú local ở `ai/data/collected/annotations/field-notes-2026-12-02.local.json`, trạng thái `mapping_status=confirmed`. Metadata nam/nữ đã áp dụng đúng phạm vi 001–005/006–009; 010–012 giữ chưa xác định. Ghi chú trường hợp 005 được lưu local theo lời Trung, chưa xác minh độc lập; không đổi nhãn stress vì thông tin ASD. Không thay nguồn gốc, canonical CSV, model hoặc firmware.

## Cách lưu thay đổi

`scripts/apply_dataset_annotations.py` nhận nguồn + ghi chú đã xác nhận và xuất **bộ mới** gồm nguồn gốc, raw đã chỉnh nhãn, ghi chú và manifest. Công cụ kiểm hash nguồn, đúng mã/lượt/nhãn cũ và tính lại toàn bộ audit khi verify; từ chối ghi đè bộ khác. Chỉ sửa `label/context` của lượt được chỉ định; các số đo và mã gốc giữ nguyên.

Đã điền sửa đổi cụ thể với `batch_number`, `subject_id`, `expected_label`, `expected_context`, `label`, `context`, `evidence` trong file local. Lệnh đã chạy:

```powershell
.\.venv\Scripts\python.exe scripts/apply_dataset_annotations.py --source raw_captures.jsonl --annotations ai/data/collected/annotations/field-notes-2026-12-02.local.json --output ai/data/collected/imports/field-annotations-v1
.\.venv\Scripts\python.exe scripts/apply_dataset_annotations.py --verify ai/data/collected/imports/field-annotations-v1
```

Từ raw mới, đã tái tạo CSV/nhật ký/manifest ở bundle riêng bằng `scripts/rebuild_device_dataset.py`; không sửa CSV một mình. Tiếp tục chia theo người/phiên và đánh giá trên bộ có phiên bản; không đưa giới tính hoặc ASD vào model đang phát hiện stress chỉ vì có thêm ghi chú.

Thư mục local `ai/data/collected/imports/field-annotations-v1/` gồm:

- `source_raw_captures.jsonl`: giữ nguyên byte nguồn trước sửa.
- `raw_captures.jsonl`: toàn bộ nguồn, đã chỉnh đúng lượt 48.
- `annotation_manifest.json`: hash, trước/sau và phạm vi từng nhóm.
- `cohorts/field_raw_captures.jsonl`: chỉ 12 người THCS.
- `cohorts/legacy_raw_captures.jsonl`: ba mã REAL cũ.
- `derived-all/`: tái tạo toàn bộ 49 lượt sau sửa, giữ 715 cửa sổ theo công thức cũ.
- `derived-field/`: tái tạo riêng đợt 12 người, 13 lượt/727 snapshot/40 cửa sổ theo công thức cũ.

| Phạm vi sau sửa | Không stress | Stress |
|---|---:|---:|
| Snapshot của 12 người thực nghiệm | 668 | 59 |
| Lượt của 12 người thực nghiệm | 12 | 1 |
| Cửa sổ theo công thức cũ của 12 người | 39 | 1 |
| Snapshot của toàn bộ file | 7.157 | 1.814 |
| Cửa sổ theo công thức cũ của toàn bộ file | 572 | 143 |

**Giới hạn ML quan trọng:** trong riêng đợt 12 người, chỉ 011 có nhãn stress; 11 người còn lại chỉ có nhãn không stress, không có người nào đủ cả hai nhãn. Khi giữ người 011 làm test, train trên 11 người còn lại không có lớp stress. Vì vậy chưa thể dùng riêng đợt này chứng minh khả năng nhận stress ở người mới hoặc huấn luyện stress độc lập đáng tin cậy. Cửa sổ stress duy nhất là đoạn 59 snapshot; không coi đó là nhiều ví dụ stress độc lập. Giữ bản WESAD/REAL làm đối chứng và tách rõ nguồn khi đánh giá.

Hash nguồn gốc không đổi: `8f186d8c7ada53a88076953f86bc86cae9fc9466d7dde5fed872c8d3b590e499`.

Hash raw toàn bộ sau sửa: `ea6e5bc65713ad43b6caa15b591941cf0898f90124a61bd64977777b1895c472`.

Hash raw riêng đợt THCS: `03e0b8d268f7bec8cd1014d4c9dd271cd19ad13c14f3d1564fbea4bb5a2b6e16`.

## Kiểm chứng

- 11 test annotation bằng dữ liệu giả: sửa đúng đích, giữ số đo, chặn ánh xạ chưa xác nhận/hash sai/nhãn cũ sai/lượt lặp/ngữ cảnh sai/bool giả nhãn, chạy lặp không ghi lại và phát hiện sửa file hoặc trộn sai nhóm.
- Chạy cùng 15 test tái tạo: **26 test đạt**.
- Đã áp dụng và verify bundle thực tế, kiểm lại cả hai bộ CSV tái tạo. File gốc giữ nguyên hash; dữ liệu người tham gia/ghi chú/bundle bị Git bỏ qua. Không train hoặc nạp model mới.
