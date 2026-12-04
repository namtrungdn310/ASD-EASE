"""Create notebook 13 once; all-current-data refit, not a new test score."""
from pathlib import Path
import nbformat as nb
from create_shared_stress_notebooks import SETUP, md, code

ROOT = Path(__file__).resolve().parents[1]


def main():
    path = ROOT/'ai/notebooks/13-final-all-data-refit-and-export.ipynb'
    if path.exists(): raise FileExistsError('Keep the executed notebook: '+str(path))
    cells=[md('''
    # 13. Huấn luyện bản cuối bằng toàn bộ dữ liệu hiện có

    Theo yêu cầu của Trung: dùng WESAD + REAL_P01/P02/P03 + THCS001–012, chưa cần thu người mới.
    Khi thu bổ sung về sau, mã REAL bắt đầu từ **REAL_P04**; không thay mã người cũ.

    Cần phân biệt hai việc:
    1. Notebook07–12 đã chia theo người, chọn cấu hình và lưu đánh giá lịch sử.
    2. Notebook13 dùng cả ba tập lịch sử để fit **một artifact cuối mới**, sau khi chốt cấu hình.
       Do đã học cả test cũ, bản này không còn test độc lập trong dữ liệu đang có.

    Không tìm tiếp cấu hình/ngưỡng theo THCS; không dùng điểm train hoặc gắn điểm test của model cũ
    làm độ chính xác của model mới. Notebook vẫn hoàn tất fit và export số học bằng dữ liệu hiện có.
    '''),code(SETUP+'''
from src.models import final_refit as final
RUN=final.RUN
print('Final model run:',RUN)
print('Historical reports are preserved; no new data collection required for this fit.')
'''),md('''
    ## 1. Khóa cấu hình trước khi huấn luyện toàn bộ

    Giữ A32, Extra Trees64 cây/depth5/leaf10, xác suất raw và ngưỡng0,44 từ lựa chọn đã khóa.
    Không thêm tầng lọc, thay HR/Kalman hoặc tăng thời gian chờ dự đoán.
    '''),code('''
plan=final.begin_run()
display(pd.DataFrame([{'model_version':plan['model_version'], 'rows':plan['training_rows'],
    'feature_count':len(plan['feature_names']), 'threshold':plan['selection']['threshold'],
    'independent_test_available':plan['independent_test_available_for_this_refit'],
    'production_changed':plan['production_changed']}]).T)
display(pd.DataFrame([{'nguồn':c,'cửa sổ':n,'mã người':plan['subject_counts_by_cohort'][c]}
    for c,n in plan['cohort_counts'].items()]))
print('Nhãn:',plan['class_counts'],'| không nhân bản/oversample dữ liệu.')
'''),md('''
    ## 2. Kiểm kê dữ liệu thật đưa vào fit

    Giữ mọi cửa sổ đã chuẩn hóa, kể cả đoạn ngắn hoặc thiếu. Không đổi nhãn011 mà Trung đã xác nhận.
    Điền thiếu bằng median học từ toàn bộ tập fit cuối; không điền HR cố định75 để giả số đo.
    Metadata người/phiên/nguồn chỉ dùng truy xuất nguồn và trọng số, không nằm trong X.
    '''),code('''
X,y,rows=final.load_all()
assert X.shape==(3854,32) and len(rows)==len(y)
metadata=pd.DataFrame(rows)
display(metadata.groupby(['original_partition','cohort']).agg(
    windows=('window_id','size'), people=('subject_group','nunique'), stress=('label','sum')))
display(pd.DataFrame({'feature':study.FEATURES,'missing_rows':np.isnan(X).sum(axis=0)}).query('missing_rows>0'))
print('Đủ',len(set(metadata.window_id)),'ID cửa sổ khác nhau. X chỉ có32feature theo thứ tự đã khóa.')
'''),md('''
    ## 3. Fit một lần, khóa artifact cuối

    Trọng số người/lớp theo công thức đã dùng, seed giữ nguyên. Thay số luồng suy luận thành1 để tránh
    overhead thread cho mỗi vector; không đổi cách cây học. Không in accuracy/F1 trên chính tập fit.
    '''),code('''
lock=final.fit_all()
report=study.read_json(RUN/'refit_report.json')
display(pd.DataFrame([report]).T)
bundle=final.load_model()
np.testing.assert_allclose(bundle['pipeline'].named_steps['imputer'].statistics_,np.nanmedian(X,axis=0))
assert bundle['threshold']==plan['selection']['threshold']
print('Model:',bundle['model_version'],'| SHA256:',lock['model_sha256'])
print('Bản mới đã học cả test lịch sử; không có điểm test độc lập cho artifact này.')
'''),md('''
    ## 4. Export bộ suy luận C++ riêng và kiểm số học

    Dùng3854vector lịch sử +512probe số học tổng hợp +1probe toàn missing.
    Probe tổng hợp chỉ kiểm implementation, không phải dữ liệu cảm biến hay dữ liệu tăng cường để train.
    Compile C++17 thật rồi so với Python, kiểm cả hai phía của các điểm cắt float32.
    Đây là **parity tính toán**, không phải độ chính xác nhận biết stress.
    '''),code('''
numeric=final.numeric_parity()
display(pd.DataFrame([numeric['native']]).T)
display(pd.DataFrame([numeric['python_latency']]).T)
assert numeric['native']['class_mismatches']==0
assert final.verify_refit()==lock
print('Production header written:',numeric['native']['production_header_written'])
print('ESP measured:',numeric['native']['esp_measured'],'| raw→feature extractor ported:',numeric['full_feature_extractor_ported'])
'''),md('''
    ## 5. Bàn giao và điểm nối tích hợp

    Bản mới có32feature; firmware production đang36feature. Không chép riêng trọng số/header32feature
    vào extractor36feature hiện tại. Cần nối extractor đúng công thức/đơn vị/cửa sổ rồi kiểm parity pipeline
    và build firmware, trước khi nạp thiết bị. Model đang chạy chưa bị thay trong notebook này.

    Việc kiểm trên người mới không chặn hoàn tất huấn luyện lần này. Đó là bước kiểm chứng ngoài dữ liệu fit,
    có thể thực hiện sau với REAL_P04 trở đi, giữ mã đúng một người và nhãn độc lập model.
    '''),code('''
history=final.verify_preserved_history()
summary={'status':report['status'], 'model_version':bundle['model_version'],
    'rows_fitted':len(y), 'feature_count':32, 'threshold':bundle['threshold'],
    'model_sha256':lock['model_sha256'], 'numeric_parity':numeric['native'],
    'independent_accuracy_claim':False, 'production_changed':False,
    'future_real_subject_start':'REAL_P04', 'history':history,
    'next_step':'Port and verify the complete shared32 extractor/inference pipeline before ESP integration'}
study.write_json(RUN/'handoff.json',summary)
display(pd.DataFrame([history]))
print('Hoàn tất fit toàn bộ dữ liệu hiện có và export C++ local; chưa flash.')
print('Bước tiếp theo: nối extractor32feature và kiểm toàn pipeline trước tích hợp ESP.')
''')]
    notebook=nb.v4.new_notebook(cells=cells,metadata={
        'kernelspec':{'display_name':'Python 3 (.venv)','name':'python3','language':'python'},
        'language_info':{'name':'python','version':'3.12.10'}})
    nb.validate(notebook); nb.write(notebook,path)
    print(path.name,'code cells:',sum(c.cell_type=='code' for c in cells))


if __name__=='__main__':main()
