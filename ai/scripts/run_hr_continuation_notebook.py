"""Build notebook 17, execute in order, and persist every completed cell."""
from pathlib import Path
import asyncio
import sys

import nbformat as nbf
from nbclient import NotebookClient

AI=Path(__file__).resolve().parents[1]
PATH=AI/'notebooks/17-hr-continuation-comparison.ipynb'


def build():
    md=nbf.v4.new_markdown_cell;code=nbf.v4.new_code_cell
    cells=[md('''# 17 — Có nên đưa HR duy trì vào AI?

So sánh A: HR quan sát; B: HR giữ trọng số 0,25; C: giảm theo tuổi; D: giới hạn tổng đóng góp 0,25.
Chỉ HR trung bình thay đổi. Không nhân BPM hoặc xác suất với 0,25. Không đổi model/firmware đang chạy.

**Đánh giá lại dữ liệu đã dùng, không phải test độc lập mới.** WESAD + REAL_P01–P03 + THCS001–012, chia theo nhóm người liên kết; cùng fold và dữ liệu cho mọi ứng viên.
Dữ liệu lịch sử chỉ có quan sát HR theo giây, thiếu tuổi/mã từng nhịp thật. Phép thử không khẳng định tái hiện chính xác nét vàng trên Dashboard.'''),
    code('''from pathlib import Path
import sys, json, time
import pandas as pd
from IPython.display import display, Markdown
cwd = Path.cwd().resolve()
AI = next(p for p in (cwd, *cwd.parents) if (p/'src/models/hr_continuation_study.py').exists())
if str(AI) not in sys.path: sys.path.insert(0, str(AI))
from src.models import hr_continuation_study as experiment
from src.models.hr_continuation_reporting import table, save_report
X, y, rows, groups = experiment.begin()
display(pd.DataFrame([{'Cửa sổ':len(y),'Feature':X.shape[1], 'Mã người':len({r['subject_group'] for r in rows}),
                      'Nhóm liên kết':len(set(groups)), 'Test độc lập mới':False, 'Đổi production':False}]))
print('Đã đóng protocol và hash trước khi chạy model. Audit các outer fold: không overlap nhóm/người/recording/thời gian.')'''),
    md('''## Tính lại feature và mô phỏng mất HR

A phải tái tạo bộ 32 feature hiện hành. Các biến thể chỉ thay `hr_mean`; giữ số mẫu, tỷ lệ và độ biến thiên từ HR quan sát.
Mặt nạ che 4/8/12/20 giây mỗi 90 giây, seed cố định theo recording, không dùng nhãn. Giữ HR theo chiều thời gian, không bù từ tương lai hoặc từ người/recording khác.'''),
    code('''prepared_path=experiment.RUN/'preparation.json'
if prepared_path.exists():
    prepared=json.loads(prepared_path.read_bytes())
    assert experiment.sha(experiment.RUN/'features.npz')==prepared['features_sha256']
    preparation=prepared['scenarios']
    print('Dùng lại feature đã kiểm chứng, đúng hash protocol/dữ liệu.')
else:
    preparation=experiment.prepare()
display(pd.DataFrame(preparation).T)
print('PASS: A tái tạo bộ feature gốc; các feature ngoài hr_mean không thay đổi.')'''),
    md('''## Nested GroupCV

Ba lần chia, mỗi lần 5 fold ngoài. C của LR và ngưỡng đánh giá chọn qua 3 fold trong; imputer/scaler/trọng số chỉ học từ train.
Mỗi cell dưới chạy một fold, có checkpoint để tiếp tục. Không dùng kết quả outer held để chỉnh tham số.
Các ngưỡng Dashboard 80/90/85/65 giữ nguyên và được replay riêng; ngưỡng đánh giá nhị phân trong train không sửa logic cảnh báo.''')]
    for seed in (20261203,20261204,20261205):
        for fold in range(5):
            cells.append(code(f'''started=time.perf_counter()
result=experiment.outer({seed},{fold})
display(pd.DataFrame([{{'Phương án':v,'C':r['chosen_spec']['params']['C'],'Ngưỡng từ inner OOF':r['threshold']}} for v,r in result['variants'].items()]))
print('Seed {seed}, outer fold {fold+1}/5 hoàn tất; không rò rỉ nhóm. Giây cell:',round(time.perf_counter()-started,2))'''))
    cells.extend([md('''## Đối chiếu chất lượng

Điểm chính cân bằng cohort/người; bootstrap ghép cặp theo nhóm liên kết, không theo cửa sổ chồng nhau. Điều kiện đã cố định trong protocol trước khi chạy.
Báo riêng Accuracy, F1/Recall Stress, báo nhầm và replay cảnh báo. THCS rất ít cửa sổ Stress, không diễn giải điểm cao là đã chứng minh tổng quát ngoài thực tế.'''),
        code('''report=experiment.summarize()
display(Markdown(table(report)))
display(pd.DataFrame([{ 'Phương án':v,'Chênh lệch điểm chính':c['delta_primary'],
    'CI95':c['bootstrap']['ci95'],'Đạt toàn bộ':c['quality_gate_pass'],
    'Điều kiện chưa đạt':', '.join(k for k,ok in c['checks'].items() if not ok)} for v,c in report['comparisons'].items()]))
for scenario in ('gap4','gap8','gap12','gap20'):
    display(Markdown('### '+scenario+'\\n\\n'+table(report,scenario)))
print('Quyết định:',report['decision'])'''),
        md('''## Parity C++ và chi phí

Prototype chỉ dùng trong tests native, không nằm luồng firmware. Đo thời gian trên laptop; không coi là số đo ESP32. Không cần nạp firmware thử chỉ để tạo số liệu.'''),
        code('''from src.models.hr_continuation_native import verify
native=verify()
experiment.write(experiment.RUN/'native.json',native)
display(pd.DataFrame(native['cost']['timings']))
print('Parity:',native['parity'],'| Cửa sổ:',native['window_comparisons'],'| RAM prototype:',native['cost']['candidate_bytes'],'byte')
print('Scope:',native['cost']['scope'],'| Đã nạp board:',native['board_run'])'''),
        md('''## Kết luận và bảo toàn hệ thống

Không thay model nếu chưa chứng minh lợi ích trên dữ liệu giữ lại. Dù một ứng viên đạt offline, vẫn cần provenance tuổi HR thật và kiểm pipeline trước khi thay firmware. Tất cả model/feature/dữ liệu production phải giữ nguyên hash.'''),
        code('''assert experiment.protected()==json.loads((experiment.RUN/'plan.json').read_bytes())['protected_before']
path=save_report()
print('Báo cáo:',path.relative_to(AI.parent))
print('Model live vẫn shared_lr_all15_wesad_v2; RR/Kalman/LED và logic hiệu chuẩn/cảnh báo không đổi.')
print('Kết luận:',report['decision'])''')])
    return nbf.v4.new_notebook(cells=cells,metadata={'kernelspec':{'display_name':'Python (.venv)','language':'python','name':'python3'},
        'language_info':{'name':'python','version':sys.version.split()[0]}})


def main():
    notebook=build();nbf.write(notebook,PATH)
    for index,cell in enumerate(notebook.cells):
        if cell.cell_type=='code':compile(cell.source,f'notebook17-cell{index+1}','exec')
    if sys.platform=='win32':asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    def saved(cell,cell_index,**kwargs):
        nbf.write(notebook,PATH)
        print(f'CELL {cell_index+1}/{len(notebook.cells)} SAVED',flush=True)
        for output in cell.get('outputs',[]):
            if output.get('output_type')=='stream':print(output.get('text','').strip(),flush=True)
    client=NotebookClient(notebook,timeout=1800,kernel_name='python3',
        resources={'metadata':{'path':str(AI)}},on_cell_executed=saved)
    try:client.execute()
    finally:nbf.write(notebook,PATH)
    print('Notebook execution complete.',flush=True)


if __name__=='__main__':main()
