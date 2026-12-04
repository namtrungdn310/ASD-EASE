"""Create notebook 12 once, preserving any existing executed outputs."""
from pathlib import Path
import sys

import nbformat as nb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from create_shared_stress_notebooks import ROOT, SETUP, code, md


def main():
    path = ROOT / "ai/notebooks/12-development-feature-ablation.ipynb"
    if path.exists():
        raise FileExistsError("Refuse to overwrite notebook outputs: " + str(path))
    sys.path.insert(0, str(ROOT / "ai"))
    from src.models import ablation_study_v2 as a
    from src.models import shared_stress_study as study

    cells = [md('''
    # 12. So sánh ba nhóm đặc trưng trên train/validation

    Chạy từng cell từ trên xuống. Mục tiêu: kiểm tra việc bỏ cột độ phủ trực tiếp và mức GSR
    có cải thiện khả năng chuyển nguồn hay không. Không mặc định ít feature sẽ tốt hơn.

    Đây là **thử nghiệm phát triển**, không phải kiểm chứng thực địa mới. Test v1 đã được xem;
    notebook này không đọc test để dự đoán hoặc lựa chọn. Mô hình/ngưỡng v1, HR/Kalman và production giữ nguyên.
    Không thêm thời gian chờ hoặc cổng chặn vào luồng đang chạy.
    '''), code(SETUP + '''
from src.models import ablation_study_v2 as a
RUN = a.RUN
print('Ablation run:', RUN)
'''), md('''
    ## 1. Khóa dữ liệu, cách chia và phép so sánh

    A32 giữ nguyên; B29 bỏ ba cột độ phủ; C22 bỏ thêm bảy cột mức GSR.
    Mọi nhóm dùng cùng người, cùng năm fold, trọng số, tập cấu hình và cách chọn ngưỡng.
    Imputer/missing indicator vẫn giữ nên chưa thể nói đã loại bỏ mọi dấu vết thiếu dữ liệu.
    GSR còn lại cũng chưa được chứng minh tương đương vật lý giữa hai loại cảm biến.
    '''), code('''
plan = a.begin_run()
subsets = a.feature_sets()
display(pd.DataFrame([{'nhóm': name, 'số feature': value['count'],
    'bỏ khỏi X': ', '.join(value['excluded']) or 'Không'} for name, value in subsets.items()]))
print('Cấu hình/nhóm:', len(study.specifications()), '| tổng:', len(subsets)*len(study.specifications()))
print('Chọn ngưỡng: số đếm phân số chính xác; không dùng tổng float để phá đồng hạng.')
print('Test cũ: cấm dự đoán/xếp hạng. Người thu mới: 0. Production: giữ nguyên.')
'''), code('''
X, y, rows = a.load_development('train')
VX, vy, vrows = a.load_development('validation')
assert X.shape == (2441,32) and VX.shape == (740,32)
groups = study.group_ids(rows)
folds = a.fold_indices()
coverage = np.zeros(len(y), dtype=int)
fold_table = []
for i, (training, held) in enumerate(folds, 1):
    assert not set(groups[training]) & set(groups[held])
    coverage[held] += 1
    fold_table.append({'fold': i, 'train': len(training), 'held': len(held),
        'trùng nhóm': 0, 'người held': ', '.join(sorted({rows[j]['subject_group'] for j in held}))})
assert np.all(coverage == 1)
display(pd.DataFrame(fold_table))
print('Train:',X.shape,'| Validation:',VX.shape,'| Mỗi dòng train có đúng 1 dự đoán OOF.')
'''), md('''
    ## 2. Huấn luyện trong train: mỗi cell một cấu hình

    OOF là dự đoán khi dòng đó nằm ngoài phần dùng để fit. Imputer, scaler và model fit lại
    trong từng fold. Ngưỡng được chọn từ OOF train, không từ validation hoặc test.
    Điểm OOF đã dùng chọn cấu hình nên chỉ là điểm phát triển, không phải ước lượng cuối không chệch.
    ''')]
    for subset in a.feature_sets():
        cells.append(md(f"### {subset} — {a.feature_sets()[subset]['count']} feature"))
        for spec in study.specifications():
            cells.append(code(f'''
# {subset}: {spec['name']}
cv_result = a.cv_candidate({subset!r}, {spec!r})
display(a.cv_table(feature_set={subset!r}).loc[lambda t: t.model.eq({spec['name']!r})])
print('5 fold; validation dùng fit:', cv_result['validation_used_in_fit'],
      '| đọc test:', cv_result['historical_test_loaded'])
'''))
    cells.extend([md('''
    ## 3. Chốt một cấu hình/họ bằng OOF train, rồi mở validation

    Có 8 họ cho mỗi nhóm: Dummy, Logistic, cây đơn, Random Forest, Extra Trees,
    HistGradientBoosting, XGBoost và CatBoost. Không mở rộng tìm kiếm sau khi xem kết quả.

    Mỗi họ fit lại trên toàn train. Sigmoid fit bằng OOF train; validation chỉ chọn raw/sigmoid
    theo log-loss. Ngưỡng sigmoid ánh xạ từ ngưỡng train, giữ nguyên các lớp dự đoán.
    Validation đã được dùng phát triển nhiều lần; điểm tốt hơn chưa chứng minh tốt hơn trên người mới.
    '''), code('''
winners = {subset: a.family_winners(subset) for subset in subsets}
display(pd.DataFrame([{'nhóm': subset, 'họ': w['spec']['family'], 'cấu hình': w['spec']['name'],
    'ngưỡng OOF': w['threshold_raw']} for subset, entries in winners.items() for w in entries]))
assert all(len(entries)==8 for entries in winners.values())
''')])
    families = list(dict.fromkeys(spec['family'] for spec in study.specifications()))
    for subset in a.feature_sets():
        cells.append(md(f"### Validation: {subset}"))
        for family in families:
            cells.append(code(f'''
# {subset}: {family}
winner = next(w for w in winners[{subset!r}] if w['spec']['family']=={family!r})
finalist = a.fit_family({subset!r}, winner)
display(a.validation_table().loc[lambda t: t.feature_set.eq({subset!r}) & t.family.eq({family!r})])
print('Fit:', finalist['fit_partition'], '| calibration fit:', finalist['calibration_fit_partition'],
      '| đầu vào:', len(finalist['feature_names']), '| sau imputation:', finalist['effective_features_after_imputation'])
'''))
    cells.extend([md('''
    ## 4. So sánh có kiểm soát: cùng một Extra Trees

    Giữ đúng 64 cây, depth5, leaf10 ở cả A/B/C. Bảng hiển thị ngưỡng cố định0,5 và
    ngưỡng đã chọn từ train. Nhờ đó không nhầm lợi ích bỏ feature với đổi model/ngưỡng.
    Balanced accuracy ở đây cân bằng từng người và từng nguồn; không đồng nghĩa accuracy gộp.
    '''), code('''
controlled = a.controlled_extra_table()
display(controlled)
fig, axes = plt.subplots(1,3, figsize=(11,3), layout='constrained')
labels = ['A32','B29','C22']
for axis, metric, title in zip(axes,
    ['cohort_person_ba','stress_recall','false_positive_rate'],
    ['BA cân bằng người/nguồn','Độ nhạy stress','Tỷ lệ báo nhầm']):
    for point, marker in [('fixed_raw_0.5','o'),('train_selected','s')]:
        frame = controlled[controlled.operating_point.eq(point)]
        axis.plot(labels, frame[metric], marker=marker, label=point)
    axis.set(title=title, ylim=(0,1)); axis.grid(axis='y',alpha=.2)
axes[0].legend(fontsize=8)
fig.savefig(RUN/'controlled_extra_validation.png', dpi=150)
plt.show()
'''), md('''
    ## 5. Khóa ứng viên phát triển

    Chọn theo thứ tự đã khai báo: BA cân bằng người/nguồn, stress F2, macro F1,
    log-loss và ước lượng tài nguyên. Tính các điểm đồng hạng bằng phân số chính xác.
    Khóa toàn bộ bằng chứng, kể cả OOF. Không fit thêm vào run đã khóa.
    '''), code('''
validation = a.validation_table()
display(validation)
lock = a.select_development_candidate()
display(pd.DataFrame([{k: v for k,v in lock.items() if k!='evidence_sha256'}]).T)
subset, name = lock['selected_feature_set'], lock['selected_model']
selected = study.read_json(RUN/'finalists'/subset/name/'validation.json')
bundle = a.load_bundle(subset, name)
prob = a.predict_bundle(bundle, VX)
report = study.grouped_metrics(vy, prob, vrows, bundle['threshold'])
display(pd.DataFrame(report['by_cohort']).T)
display(pd.DataFrame(report['by_subject']).T[['rows','positive','negative','stress_recall','false_positive_rate','balanced_accuracy']])
assert not lock['old_test_scored'] and not lock['deployment_ready']
'''), md('''
    ## 6. Kiểm tốc độ trên laptop và đầu vào đúng thứ tự

    Copy model để đo một luồng, không sửa artifact đã khóa. Bao gồm chọn feature, imputation,
    model và sigmoid nếu có. Đây không phải thời gian ESP hoặc độ trễ ESP→Dashboard.
    Thay các cột đã loại bằng giá trị khác phải không đổi dự đoán.
    '''), code('''
import copy, time
single = copy.deepcopy(bundle)
if 'n_jobs' in single['pipeline'].named_steps['model'].get_params():
    single['pipeline'].named_steps['model'].set_params(n_jobs=1)
with study.threadpool_limits(limits=1):
    assert np.allclose(a.predict_bundle(single,VX),prob,rtol=0,atol=1e-12)
    for _ in range(20): a.predict_bundle(single,VX[:1])
    durations=[]
    for _ in range(200):
        start=time.perf_counter_ns(); a.predict_bundle(single,VX[:1])
        durations.append((time.perf_counter_ns()-start)/1e6)
latency={'iterations':200,'median_ms':float(np.median(durations)),
    'p95_ms':float(np.quantile(durations,.95)), 'host_python_only':True,
    'threads':1,'esp_runtime_measured':False,'end_to_end_measured':False}
display(pd.DataFrame([latency]))
changed=VX.copy()
for column in subsets[subset]['excluded']:
    changed[:,list(study.FEATURES).index(column)]=123456
# Forest multi-thread summation can differ by ~1e-16. Test excluded columns
# bit-for-bit on the deterministic single-thread copy, not two parallel reductions.
assert np.array_equal(a.predict_bundle(single,changed),a.predict_bundle(single,VX))
assert a.verify_selection()==lock
print('Cột đã loại không tác động đầu ra; model/OOF/plan vẫn khớp hash.')
'''), md('''
    ## 7. Bàn giao thí nghiệm, chưa thay production

    Đối chiếu hash các file v1/nguồn/production đã bảo vệ từ notebook11; chỉ băm byte,
    không đọc test thành dữ liệu để dự đoán. Ghi lại giới hạn và bước tiếp theo.
    Không có người/nhãn mới trong notebook12. Cần đợt người thật có nhãn độc lập và
    tập giữ lại mới trước kết luận chuyển miền; không lấy lại test cũ làm nơi thử tiếp.
    '''), code('''
prior=study.read_json(study.RUN/'diagnostics-v1/diagnosis.json')['protected_hashes_before']
assert all(study.sha(Path(path).read_bytes())==digest for path,digest in prior.items())
summary={'status':lock['status'], 'selected_feature_set':subset,'selected_model':name,
    'feature_count':len(bundle['feature_names']), 'threshold':bundle['threshold'],
    'validation_report':report,'controlled_extra_validation':controlled.to_dict('records'),
    'latency':latency,'protected_files_unchanged':len(prior),'old_test_scored':False,
    'production_changed':False,'hardware_flashed':False,'new_people':0,
    'next_step':'Collect independently labeled new-device participants with a preassigned fresh holdout; preserve candidate until then'}
study.write_json(RUN/'development_summary.json',summary)
print('Hoàn tất:',len(subsets)*len(study.specifications()),'cấu hình CV, 24 finalist validation.')
print('Ứng viên:',subset,name,'| số feature:',len(bundle['feature_names']))
print('Bảo toàn:',len(prior),'hash | test cũ không chấm | production/HR giữ nguyên.')
print('Tiếp theo: thu đợt người thật/nhãn độc lập với holdout mới trước quyết định triển khai.')
''')])
    # No application UI is generated; plots are standalone research artifacts.
    notebook = nb.v4.new_notebook(cells=cells, metadata={
        "kernelspec": {"display_name": "Python 3 (.venv)", "name": "python3", "language": "python"},
        "language_info": {"name": "python", "version": "3.12.10"}})
    nb.validate(notebook)
    nb.write(notebook, path)
    print(path.name, "code cells:", sum(c.cell_type == 'code' for c in cells))


if __name__ == "__main__":
    main()
