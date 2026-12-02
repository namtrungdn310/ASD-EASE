"""Create notebook 11 once, preserving executed notebooks and model locks."""
from pathlib import Path
import nbformat as nb
from create_shared_stress_notebooks import SETUP, md, code

ROOT=Path(__file__).resolve().parents[1]


def main():
    path=ROOT/'ai/notebooks/11-device-transfer-and-error-diagnostics.ipynb'
    if path.exists():raise ValueError('Preserve the existing executed diagnostics notebook')
    cells=[md('''
    # 11. Vì sao ứng viên bỏ sót stress thực địa?

    Phân tích **sau test đã xem**, không phải một đợt kiểm chứng độc lập mới.
    Giữ nguyên model, ngưỡng0,44, nhãn, dữ liệu và firmware. Không train/fine-tune trong notebook này.

    Mục tiêu: đối chiếu dữ liệu thật, baseline GSR, liên hệ độ phủ HR và nhãn; phân biệt bằng chứng với giả thuyết.
    Không suy ngược “không stress” chỉ từ việc GSR ít biến đổi, hoặc sửa nhãn cho khớp model.
    '''),code(SETUP+'''
from src.models import transfer_diagnostics as diag
context=diag.diagnostic_context()
protected_before=diag.protected_hashes(context)
OUT=RUN/'diagnostics-v1'
OUT.mkdir(exist_ok=True)
print('Selected model:',context['lock']['selected'])
print('Already opened historical test; diagnostics only.')
print('Protected files:',len(protected_before))
'''),md('''
    ## 1. Đối chiếu cửa sổ bị bỏ sót với nguồn

    Độ phủ nhận được HR không đồng nghĩa HR đúng về sinh lý. File cũ thiếu tuổi từng nhịp, raw RED/IR và bằng chứng tiếp xúc.
    Chỉ kiểm được số snapshot/bin, gap và giá trị đã lưu; không bịa thêm chất lượng đo còn thiếu.
    '''),code('''
    case=diag.field_case(context)
    summary=case['summary']
    display(pd.DataFrame([{
        'subject':summary['subject_id'],'label':summary['label'],'context':summary['context'],
        'probability':summary['prediction'],'threshold':summary['threshold'],
        'seconds':summary['span_ms']/1000,'HR_bins':summary['observed_bins']['hr'],
        'GSR_bins':summary['observed_bins']['gsr'],'empty_bins':summary['empty_bins'],
        'HR_acquisition_age_known':summary['hr_acquisition_age_known']}]))
    print('Raw GSR range/std/unique:',summary['gsr_adc_min'],summary['gsr_adc_max'],summary['gsr_adc_std'],summary['gsr_adc_unique'])
    print('Contact independently verified:',summary['contact_verified'])
    '''),md('''
    ## 2. Sóng snapshot đã thu, không lọc hoặc làm mượt lại

    Đây là snapshot gần1Hz, không phải raw PPG đa tần số. Trục thời gian dùng timestamp thật.
    HR dao động là giá trị đã gửi; không khẳng định biến thiên đó là nhịp tim thật hay nhiễu nếu chưa có tín hiệu tham chiếu.
    '''),code('''
    samples=case['samples']
    seconds=(samples.timestamp_ms-samples.timestamp_ms.iloc[0])/1000
    obs=[]
    with (context['parent']/'observations.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            r=json.loads(line)
            if r['source']=='DEVICE' and r['subject_id']==summary['subject_id'] and str(r.get('segment_id'))==str(summary['batch_number']):obs.append(r)
    observation=pd.DataFrame(obs)
    bin_seconds=(observation.end_ms-observation.end_ms.iloc[0])/1000
    acceleration=np.linalg.norm(samples[['ax','ay','az']].to_numpy(dtype=float),axis=1)
    fig,axes=plt.subplots(2,2,figsize=(10,5))
    axes[0,0].plot(seconds,samples.gsr_raw,color='#087f72');axes[0,0].set_ylabel('GSR (ADC)')
    axes[0,0].set_title('Raw GSR: span = 4 ADC counts')
    axes[0,1].plot(bin_seconds,observation.gsr_change,color='#087f72');axes[0,1].set_ylabel('|ln(GSR / initial baseline)|')
    axes[0,1].set_title('Frozen candidate transform')
    axes[1,0].plot(seconds,samples.hr_bpm,color='#163fff');axes[1,0].set_ylabel('HR snapshot (bpm)')
    axes[1,1].plot(seconds,acceleration,color='#a7641e');axes[1,1].set_ylabel('Acceleration norm (m/s²)')
    for ax in axes.flat:ax.set_xlabel('Seconds from capture start');ax.grid(alpha=.15)
    fig.tight_layout();fig.savefig(OUT/'case_observations.png');plt.show()
    '''),md('''
    ## 3. Baseline GSR có cùng ý nghĩa giữa các nguồn không?

    Replay độc lập kiểm công thức frozen trên toàn bộ dòng quan sát. Công thức đúng không đồng nghĩa baseline sinh lý đúng.
    `WESAD_SOURCE_CODE:0` là đoạn chuyển tiếp/không dùng nhãn trong WESAD, **không phải nhãn nhị phân0 = không stress**.
    Mốc lấy khi đang active/stress không thể tự gọi là mốc nghỉ chỉ vì đó là5giây đầu.
    '''),code('''
    baselines,replayed=diag.baseline_table(context)
    display(baselines.groupby(['cohort','baseline_unit','source_condition']).size().rename('baseline_events').reset_index())
    display(baselines[(baselines.cohort=='field') & baselines.source_condition.str.startswith('1:')][
        ['subject_id','baseline','support_start_ms','ready_at_ms','source_condition','independent_rest_baseline_documented']])
    print('Replayed observations:',replayed,'| baseline events:',len(baselines))
    print('Mathematical replay matches; physical ADC-to-microsiemens calibration remains unknown.')
    '''),md('''
    ## 4. Lệch phân bố và liên hệ nhãn trong train

    Đối chiếu train/validation/test đã xem để tìm vấn đề, không dùng bảng này chọn lại model hoặc ngưỡng.
    Tỷ lệ ngoài percentile1–99 của train chỉ là mô tả, không phải cổng chặn dự đoán hay xác suất OOD.
    Không báo p-value từ cửa sổ chồng lấn như thể chúng độc lập.
    '''),code('''
    distributions,train_associations=diag.distribution_tables(context)
    display(distributions[distributions.feature.isin(['gsr_change_mean','gsr_change_std','hr_observed_ratio'])][
        ['partition','cohort','feature','windows','people','median','p10','p90','outside_train_p01_p99_fraction']])
    display(train_associations)
    selected=distributions[distributions.feature=='gsr_change_mean']
    fig,ax=plt.subplots(figsize=(9,3))
    labels=(selected.partition+'/'+selected.cohort).to_list()
    ax.bar(labels,selected['median'],color=['#163fff' if c=='wesad' else '#087f72' for c in selected.cohort])
    ax.set_yscale('log');ax.set_ylabel('Median GSR relative-change mean (log axis)')
    ax.tick_params(axis='x',rotation=20);fig.tight_layout();fig.savefig(OUT/'gsr_domain_shift.png');plt.show()
    '''),md('''
    ## 5. Model thực sự cộng/trừ những gì ở cửa sổ này?

    Mỗi cây có xác suất ở root; đi xuống từng nhánh tạo thay đổi xác suất gắn với feature của nhánh đó.
    Lấy trung bình64cây: root + tổng thay đổi = xác suất raw chính xác.
    Đây là phân rã theo đường đi, phụ thuộc cấu trúc cây, **không phải SHAP hoặc bằng chứng nhân quả**.
    '''),code('''
    bundle=study.load_bundle(context['lock']['selected'])
    contributions,reconstruction=diag.path_contributions(bundle,case['X'])
    display(contributions[['feature','model_input','probability_change','group']])
    grouped=contributions.groupby('group').probability_change.sum().sort_values()
    display(grouped.to_frame())
    print('Root:',reconstruction['root_probability'])
    print('Reconstructed/predicted:',reconstruction['reconstructed_raw_probability'],reconstruction['raw_probability'])
    print('Reconstruction error:',reconstruction['reconstruction_error'])
    fig,ax=plt.subplots(figsize=(8,3))
    ax.barh(grouped.index,grouped.values,color=['#a7641e' if v<0 else '#163fff' for v in grouped])
    ax.axvline(0,color='#b9c3d0',linewidth=1);ax.set_xlabel('Exact path probability change, not causal effect')
    fig.tight_layout();fig.savefig(OUT/'case_model_paths.png');plt.show()
    '''),md('''
    ## 6. Nhãn và khả năng phân biệt trong từng người

    Giữ nguyên nhãn stress nhẹ do ghi chú của chủ repo chỉnh. Dataset không cung cấp thang điểm chuẩn hóa cho lượt này.
    Không dùng HR cao, GSR tăng, chẩn đoán ASD hoặc dự đoán AI để tạo ground truth.
    Có cả hai nhãn khi gộp nhiều người không đồng nghĩa mỗi người đã có đủ hai trạng thái để kiểm cùng người.
    '''),code('''
    display(diag.paired_label_support(context))
    display(pd.DataFrame([{
        'subject':summary['subject_id'],'original_label':summary['original_label'],
        'original_context':summary['original_context'],'current_label':summary['label'],
        'current_context':summary['context'],'owner_correction_preserved':summary['label_corrected_by_owner']}]))
    print(summary['label_evidence'])
    print('No diagnosis/sex/person name used as feature or label override.')
    '''),md('''
    ## 7. Khóa kết quả chẩn đoán và chuẩn bị đợt thu mới

    Bằng chứng: GSR biến đổi rất nhỏ trong lượt này; baseline chưa đồng nhất bối cảnh; model có nhánh tận dụng độ phủ HR;
    THCS chỉ có một người stress và chưa có hai trạng thái trong từng người.
    Các dữ kiện này hỗ trợ giả thuyết lệch miền/shortcut, chưa chứng minh lỗi cảm biến hoặc nhãn sai.

    Bước kế tiếp là một giao thức dữ liệu mới có baseline nghỉ được ghi rõ, nhãn độc lập cảm biến, một ID/người,
    phiên riêng từng người và phân công train/validation/holdout trước khi xem nhãn/kết quả.
    Không nhân bản lượt stress duy nhất hoặc hạ ngưỡng để tuyên bố đã sửa lỗi.
    '''),code('''
    diagnosis=diag.save_diagnostics(context,protected_before)
    assert diagnosis['protected_inputs_unchanged']
    print('Saved:',OUT/'diagnosis.json')
    print('Model fitted:',diagnosis['model_fitted'],'| threshold tuned:',diagnosis['threshold_tuned'])
    print('Labels changed:',diagnosis['labels_changed'],'| protected files unchanged:',diagnosis['protected_inputs_unchanged'])
    print('Deployment ready:',diagnosis['deployment_ready'])
    '''),md('''
    ## 8. Kiểm đồng hạng số học cho quy trình v2

    Hồi quy phát hiện v1 có thể chọn ngưỡng khác ở trường hợp balanced accuracy đồng hạng,
    do thứ tự cộng số thực theo tập hợp. Giữ nguyên recipe/model/ngưỡng v1 đã khóa.
    V2 dùng điểm từ số đếm dưới dạng phân số chính xác trước khi áp dụng F2 và các tiêu chí phụ.
    Kiểm dưới đây chỉ đọc OOF train của model đã chọn, không fit lại và không chọn theo test.
    '''),code('''
    from src.models.stable_threshold import select_threshold
    _,train_y,train_rows=study.load_partition('train')
    cv_path=RUN/'cv'/context['lock']['selected']
    cv_meta=study.read_json(cv_path/'result.json')
    assert study.sha((cv_path/'oof.npy').read_bytes())==cv_meta['oof_sha256']
    stable,trace=select_threshold(train_y,np.load(cv_path/'oof.npy',allow_pickle=False),train_rows,study.protocol()['threshold_grid'])
    numeric_review={'v1_locked_threshold':context['lock']['selected_threshold'],
        'exact_train_oof_review_threshold':stable,'new_threshold_applied':False,**trace}
    study.write_json(OUT/'threshold_numeric_review.json',numeric_review)
    display(pd.DataFrame([numeric_review]).T)
    assert diag.protected_hashes(context)==protected_before
    print('v1 lock/model/source unchanged. Exact ranking is prepared for prospective v2 only.')
    ''')]
    document=nb.v4.new_notebook(cells=cells,metadata={
        'kernelspec':{'display_name':'Python 3 (.venv)','name':'python3','language':'python'},
        'language_info':{'name':'python','version':'3.12.10'}})
    nb.validate(document);nb.write(document,path)
    print(path.name,'code cells:',sum(c.cell_type=='code' for c in cells))


if __name__=='__main__':main()
