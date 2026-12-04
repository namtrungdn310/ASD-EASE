# Notebook 11 — chẩn đoán chuyển miền và chuẩn bị bước sửa

Ngày thực hiện: **02/12/2026**. Đã chạy **9 code cell** trong [notebook 11](../../ai/notebooks/11-device-transfer-and-error-diagnostics.ipynb), có bảng và biểu đồ lưu sẵn.

**Đã tìm được những yếu tố cụ thể làm model hạ xác suất ở lượt stress THCS.** Chưa đủ dữ liệu để quy toàn bộ lỗi cho cảm biến, nhãn hoặc một nguyên nhân duy nhất. Giữ nguyên model, ngưỡng0,44, nhãn đã sửa và hệ thống đang chạy; không train/fine-tune trong bước này.

## 1. Cửa sổ bị bỏ sót không phải cửa sổ rỗng

THCS011/batch48 có **59 giây**, đủ59bin GSR/ACC, có giá trị HR ở **58/59bin**, không có giây hoàn toàn mất dữ liệu. Xác suất đã khóa là **0,268624**, dưới ngưỡng0,44.

GSR gốc: **2525–2529ADC**, chỉ5giá trị nguyên khác nhau, std≈0,8104ADC; không chạm hai biên ADC. Đây là biến đổi rất nhỏ trong snapshot đã lưu. Không tự suy ra người đó không stress hoặc cảm biến hỏng: chưa có gain/hiệu chuẩn ADC, bằng chứng tiếp xúc hay raw tín hiệu đủ để phân biệt các khả năng đó.

HR trung bình cửa sổ khoảng92,11bpm, std16,35bpm; đó là số đã gửi, chưa có timestamp từng nhịp/RED/IR/tham chiếu để khẳng định biến thiên là sinh lý thật. **Độ phủ HR58/59 không phải chất lượng tín hiệu98%.**

## 2. Công thức khớp, mốc baseline chưa cùng bối cảnh

Replay độc lập **96.146 dòng quan sát**, tìm **64 lần tạo baseline**, khớp toàn bộ giá trị GSR tương đối và cờ ready của pipeline frozen. Không phát hiện sai phép tính trong replay này.

| Nguồn | Bối cảnh của5bin lấy mốc | Số lần |
|---|---|---:|
| WESAD | source code0: đoạn chuyển tiếp đầu bản ghi | 15 |
| REAL cũ | active | 21 |
| REAL cũ | rest | 8 |
| REAL cũ | stress_high | 3 |
| REAL cũ | stress_mild | 4 |
| THCS | rest | 12 |
| THCS | stress_mild | 1 |

`source code0` của WESAD **không phải** nhãn nhị phân0 của hệ thống. Lượt THCS011 tạo baseline=**2528ADC** ngay trong lượt được ghi nhận stress nhẹ; chưa có một khoảng nghỉ riêng được lưu trước lượt đó.

Vì vậy, cùng công thức `|ln(GSR/baseline)|` chưa tạo ra cùng ý nghĩa giữa nguồn. Năm giây đầu dương không tự trở thành mốc nghỉ sinh lý ổn định. Causal đúng chỉ bảo đảm không dùng tương lai, không bảo đảm baseline phù hợp.

Trung vị `gsr_change_mean` theo cửa sổ:

| Nguồn | Trung vị |
|---|---:|
| WESAD train | 0,50276 |
| REAL train | 0,09191 |
| THCS test đã xem | 0,00139 |

THCS thấp hơn WESAD train khoảng362lần và REAL train khoảng66lần ở thống kê này. Đây là mô tả các cửa sổ có tương quan, không phải kiểm định nhân quả hoặc bằng chứng tự động về gain cảm biến. Không lấy hệ số362/66 để nhân dữ liệu cho “khớp”.

[Grove](https://wiki.seeedstudio.com/Grove-GSR_Sensor/) có đầu ra analog và chỉnh độ nhạy; [Empatica](https://www.empatica.com/blog/decoding-wearable-sensor-signals-what-to-expect-from-your-e4-data/) mô tả EDA theoµS. Không áp dụng công thức ADC10bit của ví dụ Grove trực tiếp cho ADC12bit hiện tại rồi gọi là điện dẫn đã hiệu chuẩn. Điểm này cần được kiểm chứng riêng.

## 3. Model đã học một liên hệ về độ phủ HR

Trong **train WESAD**, trung vị tỷ lệ bin có HR:

- Không stress: **88,33%**.
- Stress: **66,67%**.

Trong REAL train, hai giá trị tương ứng là90% và93,33%, tức liên hệ không giống WESAD. Vì thế, độ phủ HR có thể trở thành dấu hiệu phụ của bối cảnh thu thay vì stress. Đây là giả thuyết được hỗ trợ bởi dữ liệu/model, chưa chứng minh mọi dự đoán của model đều dựa trên shortcut này.

Đã phân rã **chính dự đoán THCS011** theo đường đi root→leaf của64cây:

| Thành phần | Thay đổi xác suất raw |
|---|---:|
| Trung bình tại root | +0,500000 |
| GSR tương đối | −0,147408 |
| Số/tỷ lệ bin HR có giá trị | −0,087811 |
| Gia tốc | −0,042003 |
| Các giá trị HR | +0,045847 |
| **Kết quả** | **0,268624** |

Tổng tái tạo khớp predict với sai số≈2,22e−16. Ở lượt này, độ phủ HR cao kéo số dự đoán xuống nhiều hơn mức tăng từ nhóm giá trị HR. Không sửa chất lượng hoặc che HR để model báo stress.

Đây là phân rã xác suất theo cấu trúc cây, **không phải SHAP và không phải tác động nhân quả**. Feature tương quan có thể chia sẻ vai trò; không diễn giải một cột là nguyên nhân sức khỏe của người đeo.

## 4. Nhãn hiện có được giữ nguyên

THCS011 đã được chủ repo chỉnh từ0/rest sang1/stress_mild theo ghi chú thực nghiệm. Phân tích này không đổi lại nhãn và không dùng model để phán nhãn sai.

Nguồn dữ liệu hiện chưa lưu thang điểm stress chuẩn hóa cho lượt này. Đã hỏi thêm nguồn đánh giá (tự báo cáo/quan sát/chưa ghi rõ), chưa mặc định một phương pháp chưa được xác nhận. Nhãn stress do giao thức thí nghiệm WESAD và stress nhẹ ngoài thực địa không mặc nhiên cùng mức biểu hiện.

Trong THCS12, **không người nào có cả hai nhãn**; chỉ một người có nhãn stress. Do đó chưa tách được ảnh hưởng của danh tính/ngữ cảnh với thay đổi trạng thái trong cùng người. Chẩn đoán ASD/giới tính không được dùng để tự tạo nhãn stress.

## 5. Hướng sửa đã chuẩn bị cho bước tiếp theo

**Cập nhật sau notebook13:** Trung yêu cầu hoàn tất bằng dữ liệu hiện có, chưa tổ chức đợt thu mới. [Bản cuối đã fit/export](17-FINAL-ALL-DATA-REFIT.md); tiếp theo kiểm pipeline32feature để tích hợp. Phần thu bên dưới là đề xuất kiểm chứng về sau, không chặn công việc phần mềm. Thu bổ sung dùng khung chọn/nhập mã người đã có, không ép từ REAL_P04. Giao thức JSON cũ giữ nguyên để bảo toàn hash thí nghiệm đã khóa.

Giao thức đề xuất ở [prospective_study_v2.json](../../ai/contracts/prospective_study_v2.json). Đây là **kế hoạch**, hiện có0người/0lượt thu mới; không phải bộ dữ liệu giả đã tạo.

### Có thể làm tiếp bằng dữ liệu đang có

**Cập nhật:** [notebook12 đã hoàn tất](16-DEVELOPMENT-FEATURE-ABLATION.md), chỉ dùng **train/validation phát triển**, thử ba nhóm feature được khai báo trước:

1. **A32:** giữ nguyên ứng viên làm mốc.
2. **B29:** bỏ ba cột độ phủ trực tiếp khỏi đầu vào dự đoán; vẫn giữ chúng ở metadata/UI. Imputation vẫn có thể mã hóa thiếu dữ liệu, nên chưa được gọi là loại bỏ hoàn toàn shortcut.
3. **C22:** thêm phép thử bỏ mức GSR tương đối tuyệt đối, giữ nhóm biến đổi theo thời gian cùng HR/ACC. Các đặc trưng còn lại vẫn có thể phụ thuộc gain, chưa bảo đảm bất biến theo nguồn.

Đây là ablation kiểm giả thuyết bằng train/validation. Kết quả48cấu hình giữ A32+Extra Trees theo tiêu chí đã khóa; B29/C22 chưa có bằng chứng đủ để thay. Chưa chứng minh sửa được chuyển miền thực địa. Không thêm cổng chặn HR, không tăng thời gian chờ live và không chọn mô hình theo test THCS đã xem. Run v2 riêng; toàn bộ v1 giữ nguyên.

### Cần bổ sung cho kiểm chứng thực địa

Mục tiêu pilot đề xuất:12người mới, vai trò dự kiến6development/3validation/3holdout. Đây không phải cỡ mẫu đã chứng minh đủ bằng power analysis. Giữ một mã cho một người qua các lần đo; phân vai theo người trước khi đọc nhãn/kết quả, giữ mọi phiên cùng người cùng tập.

Mỗi người dùng một phiên mới. Với cơ chế phiên theo boot hiện tại, cần khởi động lại ESP trước người tiếp theo để có phiên mới; không sửa tên phiên/timestamp sau thu để lách kiểm nhóm. Nếu nhiều người vẫn dùng chung phiên, toàn bộ phiên phải giữ cùng nhóm.

Đề xuất thu **120giây nghỉ nền có ghi khoảng thời gian**, sau đó khoảng180giây/trạng thái quan sát được; cố gắng có cả hai trạng thái trong cùng người khi thực tế cho phép. Các thời lượng là lựa chọn pilot kỹ thuật, chưa phải tối ưu sinh lý đã chứng minh. **Đây là cách thu dữ liệu để kiểm mốc, không phải yêu cầu Dashboard hoặc model chờ120giây mới hoạt động.**

Nhãn phải có nguồn đánh giá độc lập với cảm biến/model và khoảng thời gian tương ứng; không rõ thì để pending. Không gán0 chỉ vì người ngồi yên, không gán1 từ HR/GSR cao, xác suất AI hoặc chẩn đoán ASD. Ghi nhận trạng thái tự nhiên/hoạt động phù hợp đã được người tham gia và người phụ trách đồng ý; không tạo căng thẳng chỉ để đủ nhãn.

Giữ phần cứng hiện tại, ghi placement/gain hoặc `unknown`, firmware, session/boot nếu có, cadence thực và mốc baseline/nhãn. Luồng capture cũ chỉ có snapshot khoảng1Hz; RED/IR/timestamp nhịp không có thì ghi thiếu, không nội suy thành raw nhiềuHz. File thu mới vào bundle có ngày riêng dưới `ai/data/collected/prospective/`, không ghi đè nguồn gốc hoặc model v1.

## 6. Kiểm tra và bàn giao

### Bổ sung lỗi đồng hạng số học

Kiểm thử hồi quy phát hiện `choose_threshold` của v1 cộng trung bình theo thứ tự `set`: khi balanced accuracy đồng hạng, chênh lệch cỡ1e−16 có thể lấn tiêu chí F2 phụ. Fixture tổng hợp có thể chọn0,90 thay vì0,82 tùy thứ tự cộng, dù điểm chính về mặt toán học bằng nhau. Đây là vấn đề ổn định chọn ngưỡng, không phải bằng chứng raw bị rò giữa tập.

Giữ nguyên source/plan/model v1 frozen. Đã thêm [stable_threshold.py](../../ai/src/models/stable_threshold.py) cho quy trình v2: tính điểm từ số đếm dưới dạng phân số chính xác, sau đó mới xét F2/macro F1/khoảng cách0,5 và ngưỡng thấp hơn khi vẫn đồng hạng. Các kiểm tra đảo thứ tự người, dòng và lưới ngưỡng cho cùng kết quả.

Kiểm tra riêng bằng **OOF train** của Extra Trees đã chọn: cả ngưỡng v1 khóa và cách xét chính xác đều là **0,44**. Không áp dụng một ngưỡng mới, không fit lại và không lấy test làm tiêu chí. Test v1 giờ kiểm đúng điểm chính với tolerance số thực, không còn tuyên bố tiêu chí phụ v1 ổn định; test v2 kiểm đầy đủ quy tắc đồng hạng chính xác.

Code [transfer_diagnostics.py](../../ai/src/models/transfer_diagnostics.py), test [test_transfer_diagnostics.py](../../ai/tests/test_transfer_diagnostics.py). Artifact ignored ở `ai/models/shared-stress-study-v1/diagnostics-v1/`: replay baseline, phân bố, liên hệ nhãn train, đóng góp đường đi, độ phủ hai nhãn và biểu đồ.

Đã đối chiếu hash **45 file được bảo vệ** trước/sau: model khóa, plan/test report, nguồn capture, bộ chia, các header processing và artifact production. Không đổi model/ngưỡng/nhãn hoặc các file này.

```powershell
.\.venv\Scripts\python.exe scripts/run_notebook_cells.py ai/notebooks/11-device-transfer-and-error-diagnostics.ipynb
Push-Location ai
..\.venv\Scripts\python.exe -m pytest -q tests/test_transfer_diagnostics.py
Pop-Location
```

Notebook11 hoàn tất9cell, không có error; **92test mục tiêu đạt tại mốc này**, gồm82 trước đó,7test chẩn đoán và3test xử lý đồng hạng mới. Audit tổng53codecell trên07–11 PASS;45hash bảo vệ giữ nguyên. [Notebook12 sau đó đã hoàn tất80cell/98test](16-DEVELOPMENT-FEATURE-ABLATION.md); bước tiếp theo là chuẩn bị đợt người/nhãn độc lập với holdout mới theo giao thức trên. Chưa flash hoặc thay production.
