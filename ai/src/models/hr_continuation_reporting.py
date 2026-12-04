"""Human-readable evidence from the isolated HR continuation study."""
import json
from pathlib import Path

from src.models import hr_continuation_study as study

LABELS={'observed':'A — chỉ HR quan sát','fixed025':'B — giữ 0,25',
        'decay025':'C — giảm theo tuổi','decay_budget025':'D — giới hạn tổng đóng góp'}


def table(report,scenario='original'):
    rows=['| Phương án | Điểm chính¹ | Accuracy | F1 Stress | Recall Stress | Báo nhầm² | Brier ↓ |',
          '|---|---:|---:|---:|---:|---:|---:|']
    for name,label in LABELS.items():
        s=report['mean_scores'][scenario][name];m=s['overall']
        values=[s['primary'],m['accuracy'],m['stress_f1'],m['stress_recall'],m['false_positive_rate']]
        rows.append('| '+label+' | '+' | '.join(f'{v*100:.2f}%' for v in values)+f" | {m['brier']:.4f} |")
    return '\n'.join(rows)


def save_report():
    report=json.loads((study.RUN/'report.json').read_bytes())
    native=json.loads((study.RUN/'native.json').read_bytes())
    comparisons=[]
    for variant in LABELS:
        if variant=='observed':continue
        c=report['comparisons'][variant];lo,hi=c['bootstrap']['ci95']
        comparisons.append(f"| {LABELS[variant]} | {100*c['delta_primary']:+.3f} | [{100*lo:+.3f}; {100*hi:+.3f}] | "+
            ('Đạt' if c['quality_gate_pass'] else 'Không đạt')+' |')
    lines=['# Kết quả thử HR duy trì cho AI','',
        'Ngày chạy: 03/12/2026. Model đang dùng vẫn là `shared_lr_all15_wesad_v2`.',
        '', '## Quyết định', '',
        ('**Chưa đưa HR duy trì vào model hiện tại.** Có ứng viên đạt phép thử offline, nhưng dữ liệu cũ chưa đủ thông tin tuổi từng nhịp để tái hiện và xác nhận trên firmware.'
         if report['offline_qualified_candidates'] else
         '**Không đưa trọng số 1×/0,25× vào model hiện tại.** Không ứng viên nào đạt đầy đủ tiêu chí đã đặt trước khi chạy.'),
        '', 'Nét vàng vẫn phục vụ hiển thị ngắn hạn; không biến thành HR thật hay nâng phần trăm chất lượng. Không nhân BPM hoặc xác suất với 0,25.',
        '', 'Trọng số 0,25 không có nghĩa HR đó đúng 25%. Với cách B, 12 giá trị giữ từ cùng một HR có tổng trọng số 3, có thể lấn át một quan sát mới trọng số 1. C và D kiểm tra cách giảm tác động đó; cả ba vẫn phải được đối chiếu bằng dữ liệu.',
        '', '## Cách thử', '',
        '- 3.854 cửa sổ 60 giây, bước 10 giây; 30 mã người từ WESAD + REAL_P01–P03 + THCS001–012. Giữ 20 nhóm liên kết bảo thủ của nghiên cứu trước.',
        '- 3 lần chia theo người, mỗi lần 5 fold ngoài và 3 fold trong. C, điền thiếu, chuẩn hóa, trọng số train và ngưỡng đánh giá chỉ chọn từ phần train tương ứng.',
        '- Cùng fold, cùng đầu vào ngoài HR trung bình, cùng mặt nạ mất HR cho cả bốn phương án. B–D được train lại riêng để tránh đưa feature mới vào model cũ.',
        '- B: HR thật 1; HR giữ từ quan sát cuối 0,25/giây, tối đa 12 giây. C: 0,25×(1−t/12). D: chia thêm cho 5,5 để tổng trọng số cả chuỗi giữ không quá 0,25.',
        '- Chỉ HR trung bình được dùng thêm giá trị giữ. Độ biến thiên, xu hướng, số và tỷ lệ HR quan sát vẫn từ HR quan sát; không tạo thêm bằng chứng nhịp mới.',
        '', '## Dữ liệu gốc', '',table(report), '',
        'Trong phép thử này, B giảm recall Stress từ 77,71% xuống 76,59%. C và D gần tương đương A, khoảng tin cậy chênh lệch đều đi qua 0. D tăng Accuracy khoảng 0,04 điểm phần trăm nhưng không tăng điểm chính cân bằng theo người/cohort: chưa đủ lý do thay hệ thống.',
        '', '¹ Balanced accuracy tính theo người, rồi cân bằng ba cohort. ² Tỷ lệ nhãn No stress bị phân thành Stress tại ngưỡng chỉ được chọn trong train. Các điểm là trung bình ba lần chia.',
        '', '**Ngưỡng phân loại ở bảng là ngưỡng nghiên cứu chọn trong train, không thay các ngưỡng cảnh báo 80/90/85/65 của Dashboard.** Replay các ngưỡng Dashboard được báo riêng phía dưới.',
        '', '| So với A | Chênh lệch điểm chính (điểm %) | CI 95% (điểm %) | Toàn bộ tiêu chí |',
        '|---|---:|---:|---|',*comparisons,'',
        'CI bootstrap ghép cặp 5.000 lần theo nhóm liên kết trong từng cohort; đã lấy trung bình các lần chia trước khi resample. Không coi các cửa sổ chồng nhau là quan sát người độc lập.',
        '', 'Điều kiện chưa đạt: B không tăng điểm chính, cận dưới CI không dương và recall giảm hơn 1 điểm phần trăm; C/D không tăng điểm chính và cận dưới CI không dương. Các điều kiện còn lại đạt trong phép thử này. Đây là tiêu chí lựa chọn offline, không phải siết điều kiện nhận HR khi chạy.',
        '', '## Khả năng chịu mất HR', '',
        'Che HR 4/8/12/20 giây mỗi chu kỳ 90 giây, pha cố định theo recording; không dựa vào nhãn. Train trên dữ liệu gốc, đánh giá dữ liệu giữ lại bị che; không retrain theo kết quả kịch bản.', '']
    for scenario in ('gap4','gap8','gap12','gap20'):
        lines.extend([f'### Mất HR {scenario[3:]} giây', '',table(report,scenario),''])
    lines.extend(['## Từng nguồn và cảnh báo', '',
        '| Phương án | WESAD BA/người | REAL P01–03 BA/người | THCS BA/người | HIGH trên nhãn No stress³ |',
        '|---|---:|---:|---:|---:|'])
    for variant,label in LABELS.items():
        s=report['mean_scores']['original'][variant];c=s['cohort_primary']
        # Named cohort keys are emitted explicitly to avoid silently mislabeling them.
        lines.append('| '+label+' | '+' | '.join(f'{c[k]*100:.2f}%' for k in ('wesad','legacy','field'))+f" | {s['false_high_on_label0']*100:.2f}% |")
    lines.extend(['', '³ Replay hysteresis 80/90/85/65 trên các cửa sổ theo thời gian. Đây không phải nhãn mức độ stress, không chứng minh đã gửi cảnh báo điện thoại và không tái hiện contact/grace 1 Hz.',
        '', '## Kiểm tra triển khai', '',
        f"- Python ↔ C++: {native['parity']}, {native['window_comparisons']} đối chiếu cửa sổ, sai số cho phép 1e-10.",
        f"- Prototype C++ thêm {native['cost']['candidate_bytes']} byte trạng thái cho một biến thể; không cấp phát theo chiều dài recording.",
        '- Thời gian đo dưới đây trên máy Windows, không phải ESP32. Gồm cập nhật mỗi giây và trích xuất 32 feature mỗi 10 giây; p95 có tính lần trích xuất. Độ phân giải và nhiễu host không đủ kết luận ứng viên nhanh hơn từ các số gần nhau; thời gian lớn nhất không phải bảo đảm thời gian xấu nhất trên ESP.',
        '', '| Phương án | p50 (µs) | p95 (µs) | Lớn nhất (µs) |', '|---|---:|---:|---:|'])
    for item,variant in zip(native['cost']['timings'],LABELS):
        lines.append(f"| {LABELS[variant]} | {item['all_tick_p50_us']:.3f} | {item['all_tick_p95_us']:.3f} | {item['max_us']:.3f} |")
    lines.extend(['', '## Giới hạn và bước tiếp', '',
        '- Dữ liệu này đã từng dùng nghiên cứu/refit; đây là đánh giá lại theo nhóm, không phải một test độc lập mới. THCS chỉ có 40 cửa sổ, trong đó một cửa sổ Stress: chưa đủ kết luận về khả năng phát hiện Stress tại trường.',
        '- Dữ liệu cũ chỉ có HR theo giây, không có đầy đủ mã/tuổi từng nhịp thật. Mỗi HR hợp lệ trong phép thử là một quan sát 1 Hz, không khẳng định là một nhịp độc lập. Giá trị giữ là HR cuối, không tái tạo chính xác ngoại suy nét vàng trên FE.',
        '- Dữ liệu THCS chỉ tạo hai nhóm liên kết khi giữ quan hệ recording/session của nghiên cứu trước; CI không mô tả đầy đủ biến thiên giữa 12 người THCS độc lập. Không tách lại các nhóm chỉ để tăng điểm.',
        '- Không dùng bảng này để suy ra sai số BPM. Không đủ dữ liệu chất lượng nhịp để xác định trọng số 0,25 là xác suất đúng hoặc chuẩn kỹ thuật.',
        '- Giữ pipeline AI hiện hành: HR quan sát và xử lý thiếu của model; giữ thời gian hiệu chuẩn 60 giây, cập nhật 10 giây, grace 5 giây và các ngưỡng cảnh báo đã chốt. Không chỉnh RR/Kalman/LED, không siết cổng HR.',
        '- Nếu thử tiếp trong tương lai: trước tiên ghi rõ tuổi/nguồn của từng HR tại firmware, rồi đối chiếu feature và xác suất trên cùng timeline; chỉ thử trọng số thích nghi khi có bằng chứng. Không cần thu thêm cho việc kết luận phép thử này.',
        '', f"Hash model/feature/dữ liệu nguồn giữ nguyên: **{report['protected_hashes_unchanged']}**. Production changed: **False**. Không nạp firmware thử nghiệm.",
        '', '## Tái hiện', '',
        'Mở [notebook 17](../../ai/notebooks/17-hr-continuation-comparison.ipynb) bằng kernel `.venv`. Output từng cell đã lưu. Kết quả JSON/NPZ nằm local tại `ai/models/shared-stress-study-hr-continuation-v2/`, không đưa dữ liệu cá nhân vào Git.',
        '', 'Kiểm tra riêng: `cd ai` rồi `..\\.venv\\Scripts\\python.exe -m pytest -q tests/test_hr_continuation.py`.', ''])
    path=study.REPO/'docs/ml/17-HR-CONTINUATION-RESULTS.md'
    path.write_text('\n'.join(lines),encoding='utf-8')
    return path
