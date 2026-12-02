"""Create notebook14 without overwriting previous research notebooks."""
from pathlib import Path
import nbformat as n

root=Path(__file__).resolve().parents[1]
path=root/'ai/notebooks/14-system-hardening-model-comparison.ipynb'
if path.exists():raise SystemExit('Notebook14 exists; preserving')
cells=[n.v4.new_markdown_cell('# 14 — So sánh model cùng shared32\n\nNested group CV hồi cứu trên dữ liệu đang có; không phải test độc lập mới. Giữ nguyên notebook07–13 và bản refit đã khóa.'),
       n.v4.new_code_cell("from pathlib import Path\nimport sys\nroot=Path.cwd()\nsys.path.insert(0,str(root/'ai'))\nfrom src.models import hardening_study as study\nX,y,rows,groups=study.begin()\nprint({'windows':len(y),'groups':len(set(groups)),'features':X.shape[1]})")]
for i in range(6):
    cells.append(n.v4.new_code_cell(f"report=study.run_candidate(study.SPECS[{i}])\nprint(report['spec'],report['outer_oof_metrics'])"))
cells.append(n.v4.new_code_cell('ranking=study.summarize()\nfor row in ranking: print(row)'))
n.write(n.v4.new_notebook(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'}}),path)
print('Created notebook14')
