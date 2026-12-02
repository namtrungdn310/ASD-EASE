"""Create notebook 10 without modifying previously executed 07--09."""
from pathlib import Path
import nbformat as nb
from create_shared_stress_notebooks import SETUP, md, code

ROOT = Path(__file__).resolve().parents[1]


def main():
    path = ROOT / "ai/notebooks/10-shared-native-parity-and-latency.ipynb"
    if path.exists(): raise ValueError("Preserve the existing executed notebook")
    cells = [md('''
    # 10. Độ khớp C++ và tốc độ suy luận ứng viên

    Model đã khóa ở 08, test đã báo đúng kết quả ở 09. Notebook này **không train lại, không chọn lại model/ngưỡng**.
    Chỉ kiểm suy luận bằng validation + vector tổng hợp, giữ nguyên checksum model và firmware production.

    Extra Trees đang dùng 64 cây, độ sâu tối đa 5. Bản C++ trong thư mục local là bộ suy luận model đơn lẻ,
    chưa phải pipeline 32 feature đã chạy trên ESP và không thay header 36 feature đang dùng.
    '''), code(SETUP + '''
from src.models import portable_forest
lock = study.verify_lock()
print('Locked candidate:', lock['selected'])
print('No model or threshold changes.')
'''), md('''
    ## 1. Export riêng và kiểm parity trên CPU laptop

    Giữ nguyên imputer/missing indicators/leaf probabilities/calibration.
    sklearn so sánh input float32 với ngưỡng double; export dùng điểm cắt float32 tương đương,
    kiểm cả hai phía và đúng tại ngưỡng để tránh đổi nhánh do làm tròn.

    So 740 vector validation + 512 vector tổng hợp + một vector trống toàn bộ.
    Vector tổng hợp chỉ phục vụ kiểm tính toán, không được dùng thay dữ liệu cảm biến thật hoặc để train.
    '''), code('''
    result = portable_forest.benchmark_selected()
    display(pd.DataFrame([result['native']]).T)
    print('Python n_jobs=1 median/p95 ms:',result['python_n_jobs_1']['median_ms'],result['python_n_jobs_1']['p95_ms'])
    print('Thread setting probability error:',result['python_thread_change_max_error'])
    print('Locked model modified:',result['locked_model_modified'])
    '''), md('''
    ## 2. Cách đọc kết quả

    - Native C++ được compile thật trên laptop; thời gian không phải số đo trên ESP.
    - `readonly_table_bytes` là layout bảng của compiler host, không phải peak RAM của firmware.
    - Chuyển n_jobs=1 chỉ bỏ overhead thread Python; đối chiếu xác suất trước/sau, không sửa model đã khóa.
    - Header chỉ ở `ai/models/shared-stress-study-v1/native-candidate/`, không chạm source firmware.
    - Kết quả độ đúng THCS ở notebook 09 vẫn giữ nguyên. Tăng tốc không khắc phục việc bỏ sót mẫu stress đó.
    '''), code('''
    checksum_before = lock['selected_model_sha256']
    checksum_after = study.verify_lock()['selected_model_sha256']
    assert checksum_before == checksum_after
    display(pd.DataFrame([{
        'parity': 'PASS' if result['native']['class_mismatches']==0 else 'FAIL',
        'max_probability_error': result['native']['max_probability_error'],
        'cpp_host_mean_us': result['native']['host_cpp_mean_us'],
        'host_readonly_KiB': result['native']['readonly_table_bytes']/1024,
        'esp_measured':False,'deployment_ready':False}]))
    print('Next: review device-domain transfer with more independently held-out stress participants before production deployment.')
    ''')]
    doc = nb.v4.new_notebook(cells=cells, metadata={"kernelspec": {"display_name": "Python 3 (.venv)", "name": "python3", "language": "python"},
        "language_info": {"name":"python","version":"3.12.10"}})
    nb.validate(doc)
    nb.write(doc,path)
    print(path.name, 'code cells:', sum(c.cell_type=='code' for c in cells))


if __name__ == '__main__': main()
