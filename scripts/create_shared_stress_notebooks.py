"""Create research notebooks 07--09 once; never overwrite executed notebooks."""
from pathlib import Path
import textwrap

import nbformat as nb

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "ai/notebooks"


def md(text): return nb.v4.new_markdown_cell(textwrap.dedent(text).strip())
def code(text): return nb.v4.new_code_cell(textwrap.dedent(text).strip())


SETUP = '''
from pathlib import Path
import sys, os, json
for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[name] = '2'
here = Path.cwd().resolve()
ROOT = next(p for p in [here, *here.parents] if (p / 'ai/requirements.txt').is_file())
sys.path.insert(0, str(ROOT / 'ai'))
sys.path.insert(0, str(ROOT))
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from IPython.display import display
from src.models import shared_stress_study as study
pd.set_option('display.max_columns', 18)
pd.set_option('display.precision', 4)
plt.rcParams.update({'figure.dpi': 110, 'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False})
RUN, SPLIT = study.RUN, study.SPLIT
print('Python:', sys.executable)
print('Run:', RUN)
'''


def notebook07():
    return [md('''
    # 07. Dữ liệu chung và giao thức huấn luyện

    **Chạy từng cell từ trên xuống.** Notebook này kiểm nguồn và fold, chưa train.
    Bộ 32 feature là ứng viên riêng; model 36 feature, HR/Kalman và firmware hiện tại giữ nguyên.

    Đầu vào: bộ chia đã khóa WESAD + REAL + THCS. Nhóm REAL không trùng THCS theo xác nhận của Trung.
    Tất cả THCS nằm test; không dùng nhãn/feature test để sửa mô hình.
    '''), code(SETUP), md('''
    ## 1. Khóa giao thức trước khi nhìn điểm model

    Search space nhỏ được khai báo trước; seed cố định. Script kiểm hash và lưu plan/phiên bản thư viện.
    `begin_run` không ghi đè run khác. Thay recipe hoặc nguồn cần một run mới có lý do rõ.
    '''), code('''
    plan = study.begin_run()
    split_manifest = study.read_json(SPLIT / 'manifest.json')
    display(pd.DataFrame([{ 'partition': name, 'windows': value['windows'],
        'non_stress': value['labels']['0'], 'stress': value['labels']['1'],
        'participants': len(value['subjects']) } for name, value in split_manifest['partitions'].items()]))
    print('Leakage audit:', split_manifest['protocol']['audit']['status'])
    print('Packages:', plan['packages'])
    print('Test features have NOT been loaded.')
    '''), md('''
    ## 2. Chỉ mở train và validation

    X chỉ có đúng 32 cột; y và metadata tách riêng. Không điền thiếu bằng một số HR giả.
    Số cửa sổ chồng lấn không phải số phép đo độc lập. Tỷ lệ thiếu dưới đây chưa được dùng để bỏ dữ liệu.
    '''), code('''
    X, y, rows = study.load_partition('train')
    VX, vy, vrows = study.load_partition('validation')
    assert X.shape == (2441, 32) and VX.shape == (740, 32)
    missing = pd.DataFrame({'feature': study.FEATURES, 'train_missing_pct': 100*np.isnan(X).mean(axis=0),
        'validation_missing_pct': 100*np.isnan(VX).mean(axis=0)})
    display(missing[missing.train_missing_pct.gt(0) | missing.validation_missing_pct.gt(0)])
    display(pd.DataFrame(rows).groupby(['cohort','subject_id']).agg(windows=('window_id','size'),
        stress=('label','sum'), short=('short_window','sum'), gaps=('empty_bins','sum')))
    print('Train:', X.shape, 'Validation:', VX.shape, '| missing values preserved')
    '''), md('''
    ## 3. Năm fold bên trong train, tách theo nhóm liên thông

    Cùng người/phiên/lượt không được xuất hiện ở hai phía của một fold.
    Imputer, scaler và model sẽ fit lại chỉ bằng phần train của fold; validation/test nằm ngoài CV này.
    '''), code('''
    folds = study.folds(X, y, rows)
    groups = study.group_ids(rows)
    fold_table = []
    for index, (training, held) in enumerate(folds, 1):
        assert not set(groups[training]) & set(groups[held])
        fold_table.append({'fold': index, 'train_windows': len(training), 'held_windows': len(held),
            'held_people': ', '.join(sorted({rows[i]['subject_group'] for i in held})),
            'held_stress': int(y[held].sum()), 'group_overlap': 0})
    display(pd.DataFrame(fold_table))
    study.write_json(RUN / 'inner_folds.json', fold_table)
    print('OOF coverage: every train window is held out exactly once.')
    '''), md('''
    ## 4. Quan sát dữ liệu train và đóng giao thức

    GSR là chỉ số thay đổi tương đối, chưa hiệu chuẩn ADC–µS. HR là snapshot/ước tính quan sát được.
    Gia tốc đã giữ trọng lực. Các đồ thị này chỉ mô tả train, không dùng để chọn lại feature/test split.
    '''), code('''
    fig, axes = plt.subplots(1, 3, figsize=(11, 3))
    cohorts = np.array([r['cohort'] for r in rows])
    for ax, feature in zip(axes, ('gsr_change_mean', 'acc_norm_std', 'hr_mean')):
        col = list(study.FEATURES).index(feature)
        for cohort, color in [('wesad','#163fff'), ('legacy','#087f72')]:
            values = X[cohorts == cohort, col]
            ax.hist(values[np.isfinite(values)], bins=24, alpha=.5, label=cohort, color=color, density=True)
        ax.set_title(feature); ax.set_ylabel('Density'); ax.legend(frameon=False)
    fig.tight_layout(); fig.savefig(RUN / 'train_distributions.png'); plt.show()
    print('Next: 08, train OOF candidates. No test fit, no firmware changes.')
    ''')]


def notebook08():
    cells = [md('''
    # 08. Huấn luyện và chọn ứng viên bằng validation

    **Chạy sau 07, từng cell theo thứ tự.** 16 cấu hình, 5 fold theo người/phiên.
    Code chi tiết nằm ở `ai/src/models/shared_stress_study.py`; notebook lưu output của từng bước.

    Mục tiêu chọn: balanced accuracy cân bằng nguồn/người; tiếp theo F2 stress, macro F1 và chi phí.
    Không cam kết điểm đẹp; đây là dữ liệu lịch sử và còn giới hạn chuyển miền.
    '''), code(SETUP + '\nplan = study.begin_run()\nprint("Protocol verified; test remains locked.")'), md('''
    ## 1. Pipeline, trọng số và search space

    Imputer học trung vị trong fold train. LR thêm StandardScaler; cây không cần scaler.
    Trọng số người dùng căn bậc hai có giới hạn để P01 dài không lấn hết dữ liệu, đồng thời đoạn P03 ngắn không nhận trọng số vô hạn.
    Cân bằng lớp cũng chỉ tính trên fold train. Dummy dùng prior không trọng số, ngưỡng 0,5.
    HGB tắt early-stopping ngẫu nhiên theo dòng; XGBoost/CatBoost không dùng eval_set bên ngoài train fold.
    '''), code('''
    display(pd.DataFrame(study.specifications()))
    X, y, rows = study.load_partition('train')
    weights = study.training_weights(y, rows)
    print('Train weights min/median/max:', np.round(np.quantile(weights,[0,.5,1]),3))
    display(study.estimator(next(s for s in study.specifications() if s['family']=='logistic')))
    ''')]
    for name, title in [('dummy','Dummy: mốc đoán theo tỷ lệ train'), ('logistic','Logistic Regression'),
                        ('tree','Cây quyết định nhỏ'), ('forest','Random Forest'), ('extra','Extra Trees'),
                        ('hist','Histogram Gradient Boosting'), ('xgboost','XGBoost CPU'), ('catboost','CatBoost CPU')]:
        cells.append(md(f'## 2. Huấn luyện OOF — {title}\n\nMỗi cell cấu hình dự đoán ngoài fold đúng một lần cho mỗi dòng train. Điểm OOF dùng để chọn cấu hình, chưa phải điểm nghiệm thu.'))
        for spec in [s for s in __import_specs() if s['family'] == name]:
            cells.append(code(f'''
            spec = next(s for s in study.specifications() if s['name'] == {spec['name']!r})
            result = study.cv_candidate(spec)
            display(study.cv_table().loc[lambda t: t.model == spec['name']])
            print('Completed:', spec['name'], '| 5 grouped folds | test untouched')
            '''))
    cells += [md('''
    ## 3. Chốt một cấu hình mỗi họ bằng train OOF

    Ngưỡng được chọn từ OOF train theo chỉ tiêu đã khai báo. Không thử ngưỡng dựa trên test.
    Chỉ các cấu hình thắng trong từng họ mới đi tới validation; không thêm cấu hình khi thấy điểm test.
    '''), code('''
    cv_summary = study.cv_table()
    display(cv_summary)
    cv_summary.to_csv(RUN / 'cv_summary.csv', index=False)
    winners = study.family_winners()
    print('Finalists:', [w['spec']['name'] for w in winners])
    '''), md('''
    ## 4. Fit train đầy đủ, calibration từ OOF train, kiểm validation

    Sigmoid/Platt học từ OOF train và nhãn train. So raw với sigmoid bằng log-loss validation;
    sigmoid ánh xạ cả xác suất lẫn ngưỡng để không tự đổi độ nhạy đã chọn từ train.
    Không lấy điểm calibration ngay trên những OOF dùng fit sigmoid làm bằng chứng calibration ngoài mẫu.
    ''')]
    for family in ('dummy','logistic','tree','forest','extra','hist','xgboost','catboost'):
        cells.append(code(f'''
        winner = next(w for w in study.family_winners() if w['spec']['family'] == {family!r})
        result = study.fit_family(winner)
        display(study.validation_table().loc[lambda t: t.family == {family!r}])
        print('Fitted on:', result['fit_partition'], '| validation used in fit:', result['validation_used_in_fit'])
        '''))
    cells += [md('''
    ## 5. So sánh validation và chi phí

    `estimated_table_KiB` là ước tính bảng C/C++ gọn, không phải RAM/latency ESP đã đo.
    File joblib có overhead Python nên không dùng kích thước nó thay cho kích thước firmware.
    '''), code('''
    table = study.validation_table()
    display(table)
    table.to_csv(RUN / 'validation_summary.csv', index=False)
    fig, axes = plt.subplots(1, 2, figsize=(11,3.4))
    order = table.sort_values('cohort_person_ba')
    axes[0].barh(order.model, order.cohort_person_ba, color='#163fff')
    axes[0].set_xlim(0,1); axes[0].set_xlabel('Validation: cohort/person balanced accuracy')
    axes[1].scatter(table.estimated_table_KiB, table.cohort_person_ba, color='#087f72')
    for _, r in table.iterrows(): axes[1].annotate(r.model, (r.estimated_table_KiB,r.cohort_person_ba), fontsize=8)
    axes[1].set_xlabel('Estimated compact tables (KiB)'); axes[1].set_ylim(0,1)
    fig.tight_layout(); fig.savefig(RUN / 'validation_quality_cost.png'); plt.show()
    '''), md('''
    ## 6. Khóa lựa chọn trước khi mở test

    Khóa ghi model, checksum, calibration, ngưỡng và bằng chứng validation. Sau khóa không fit/refit ứng viên.
    Có thể ứng viên chất lượng tốt nhất và ứng viên qua sàng lọc tài nguyên khác nhau; ghi cả hai, chưa tự thay firmware.
    '''), code('''
    lock = study.lock_selection()
    print('LOCKED selected:', lock['selected'])
    print('Threshold:', lock['selected_threshold'])
    print('Structural edge candidate:', lock['edge_candidate'])
    print('Deployment ready:', lock['deployment_ready'])
    print('Next: 09, one locked evaluation. No model reselection from test.')
    ''')]
    return cells


def __import_specs():
    import sys
    sys.path.insert(0, str(ROOT / 'ai'))
    from src.models.shared_stress_study import specifications
    return specifications()


def notebook09():
    return [md('''
    # 09. Đánh giá giữ lại, calibration và hiệu năng

    Chỉ chạy sau khi notebook 08 đã ghi `selection.lock.json`. **Không sửa model/ngưỡng theo điểm ở đây.**
    Kết quả là kiểm tra hồi cứu trên dữ liệu lịch sử, chưa phải nghiệm thu lâm sàng hoặc độ chính xác đồng hồ đo nhịp tim.
    THCS chỉ có một người/cửa sổ stress; báo tách nguồn và độ bất định thay vì chỉ một accuracy gộp.
    '''), code(SETUP + '\nlock = study.verify_lock()\nprint("Verified lock:", lock["selected"])'), md('''
    ## 1. Mở test sau khóa, không fit lại

    Chỉ đánh giá model đã chọn và Dummy. Kết quả được cache kèm hash khóa/prediction.
    Chạy lại notebook không chọn lại người, seed, model hay threshold.
    '''), code('''
    report = study.evaluate_locked_test()
    display(pd.DataFrame({'selected': report['selected_report']['overall'],
                          'dummy': report['baseline_report']['overall']}).T.drop(columns=['confusion_matrix']))
    print('Test used for fit:', report['test_used_for_fit'])
    print('Reselection after test:', report['reselection_after_test'])
    '''), md('''
    ## 2. Kiểm riêng nguồn và từng người

    Khi một nhóm chỉ có nhãn 0, recall stress/AUC để trống thay vì tạo điểm hoàn hảo giả.
    Những người chỉ có vài cửa sổ được báo số lượng; các cửa sổ chồng lấn không phải quan sát độc lập.
    '''), code('''
    display(pd.DataFrame(report['selected_report']['by_cohort']).T.drop(columns=['confusion_matrix']))
    display(pd.DataFrame(report['selected_report']['by_subject']).T[
        ['rows','positive','negative','balanced_accuracy','stress_recall','false_positive_rate','brier']])
    print('Field test: 12 participant codes, only ONE positive participant/window.')
    '''), md('''
    ## 3. Confusion matrix và xác suất

    Calibration curve kiểm xem xác suất phù hợp với tỷ lệ quan sát hay chưa.
    Đây là xác suất phân loại nhị phân từ model, không tự suy ra mức nhẹ/vừa/nặng hoặc chẩn đoán ASD.
    '''), code('''
    from sklearn.calibration import calibration_curve
    from sklearn.metrics import PrecisionRecallDisplay
    TX, ty, trows = study.load_partition('test')
    pred = np.load(RUN / 'test_prob.npy', allow_pickle=False)
    bundle = study.load_bundle(lock['selected'])
    fig, axes = plt.subplots(1, 3, figsize=(11,3))
    matrix = np.array(report['selected_report']['overall']['confusion_matrix'])
    axes[0].imshow(matrix, cmap='Blues')
    for (i,j), value in np.ndenumerate(matrix): axes[0].text(j,i,str(value),ha='center',va='center')
    axes[0].set_xticks([0,1],['Non-stress','Stress']); axes[0].set_yticks([0,1],['Non-stress','Stress'])
    axes[0].set_xlabel('Predicted'); axes[0].set_ylabel('Observed'); axes[0].set_title('Locked test')
    PrecisionRecallDisplay.from_predictions(ty,pred,ax=axes[1],name=lock['selected'])
    fraction, confidence = calibration_curve(ty,pred,n_bins=8,strategy='quantile')
    axes[2].plot([0,1],[0,1],color='#aab4c6',linestyle='--')
    axes[2].plot(confidence,fraction,'o-',color='#163fff'); axes[2].set_xlim(0,1); axes[2].set_ylim(0,1)
    axes[2].set_xlabel('Mean predicted probability'); axes[2].set_ylabel('Observed stress fraction')
    fig.tight_layout(); fig.savefig(RUN / 'locked_test_diagnostics.png'); plt.show()
    '''), md('''
    ## 4. Độ bất định theo nhóm người/phiên

    Bootstrap theo nhóm liên thông, trong từng nguồn; không bootstrap từng cửa sổ như độc lập.
    Có ít nhóm độc lập nên khoảng này chỉ mô tả bộ dữ liệu, không bảo đảm độ chính xác cho quần thể.
    '''), code('''
    uncertainty = study.group_bootstrap(ty,pred,trows,bundle['threshold'],iterations=1000)
    study.write_json(RUN / 'test_uncertainty.json',uncertainty)
    display(pd.DataFrame(uncertainty['intervals'],index=['lower_95','upper_95']).T)
    print('Independent components:',uncertainty['independent_components'])
    print(uncertainty['limitation'])
    '''), md('''
    ## 5. Hiệu năng CPU laptop và dự toán cấu trúc

    Đo gồm imputer/scaler/model/sigmoid trên một cửa sổ. Thời gian Python không phải thời gian ESP,
    cũng không gồm thời gian tích lũy cửa sổ 60 giây, MQTT, WebSocket hoặc frontend.
    '''), code('''
    latency = study.latency_report(bundle,TX)
    selected_validation = study.read_json(RUN / 'finalists' / lock['selected'] / 'validation.json')
    resources = {'host_latency':latency, 'structural_estimate':selected_validation['cost'],
        'joblib_file_bytes':selected_validation['joblib_file_bytes'], 'esp_profiled':False}
    study.write_json(RUN / 'resources.json',resources)
    display(pd.DataFrame([latency]).drop(columns=['platform']))
    print('Structural estimate:',selected_validation['cost'])
    print('ESP measured:',False)
    '''), md('''
    ## 6. Bàn giao ứng viên, giữ nguyên production

    Bộ 32 feature chưa có extractor C++ production tương ứng; không được đưa trọng số này vào header 36 feature.
    Dù kết quả tốt, vẫn cần kiểm chuyển miền, export/parity và đo thật trước khi thay model ESP.
    Nếu test xấu, ghi đúng kết quả; mọi vòng cải thiện sau cần xem đây là test đã dùng và có dữ liệu giữ riêng mới.
    '''), code('''
    summary = {'selected':lock['selected'], 'edge_candidate':lock['edge_candidate'],
        'threshold':bundle['threshold'], 'train_rows':2441,'validation_rows':740,'test_rows':673,
        'test_balanced_accuracy':report['selected_report']['overall']['balanced_accuracy'],
        'test_stress_f1':report['selected_report']['overall']['stress_f1'],
        'test_stress_recall':report['selected_report']['overall']['stress_recall'],
        'test_false_positive_rate':report['selected_report']['overall']['false_positive_rate'],
        'test_cohort_person_ba':report['selected_report']['cohort_equal_participant_balanced_accuracy'],
        'deployment_ready':False,'production_unchanged':True,'next':'Review transfer errors; then export/C++ parity/ESP timing before deployment'}
    study.write_json(RUN / 'handoff.json',summary)
    display(pd.DataFrame([summary]).T)
    ''')]


def main():
    notebooks = {"07-shared-data-and-training-protocol.ipynb": notebook07(),
                 "08-shared-model-training-validation.ipynb": notebook08(),
                 "09-shared-locked-test-and-performance.ipynb": notebook09()}
    for filename, cells in notebooks.items():
        path = DIRECTORY / filename
        if path.exists(): raise ValueError(f"Notebook exists; preserve its execution evidence: {filename}")
    for filename, cells in notebooks.items():
        document = nb.v4.new_notebook(cells=cells, metadata={
            "kernelspec": {"display_name": "Python 3 (.venv)", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.12.10"}})
        nb.validate(document)
        nb.write(document, DIRECTORY / filename)
        print(filename, "code cells:", sum(c.cell_type == "code" for c in cells))


if __name__ == "__main__": main()
