"""Read-only release audit; preserve frozen research and disclose runtime changes."""
import hashlib
import json
from pathlib import Path, PureWindowsPath
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ai'))
from src.models import final_refit as refit
from src.models import shared_stress_study as study
from src.models import ablation_study_v2 as ablation

REFERENCE = Path('ai/reference/firmware-before-hardening-20261203')
AUTHORIZED = {
    'ai/edge_firmware/include/processing/edge_ai_inference.h',
    'ai/edge_firmware/include/processing/hr_stability.h',
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def relative_path(saved):
    parts = PureWindowsPath(saved).parts if '\\' in saved else Path(saved).parts
    # Frozen local manifests contain the original workspace prefix.
    return Path(*parts[parts.index('ai'):]).as_posix()


def audit():
    plan = refit.check_plan()
    lock = refit.verify_refit()
    checked, changes = [], []
    for saved, expected in plan['protected_historical_files'].items():
        relative = relative_path(saved)
        current = ROOT / relative
        preserved = ROOT / REFERENCE / current.name if relative in AUTHORIZED else current
        if digest(preserved) != expected:
            raise ValueError('Frozen evidence changed: ' + relative)
        checked.append(relative)
        if relative in AUTHORIZED:
            changes.append({'path': relative, 'historical_sha256': expected,
                            'current_sha256': digest(current),
                            'reference': (REFERENCE / current.name).as_posix()})
    ablation.verify_selection()
    notebooks = {}
    import nbformat
    for path in sorted((ROOT / 'ai/notebooks').glob('*.ipynb')):
        if not 7 <= int(path.name[:2]) <= 13:
            continue
        notebook = nbformat.read(path, as_version=4)
        nbformat.validate(notebook)
        cells = [cell for cell in notebook.cells if cell.cell_type == 'code']
        assert notebook.metadata['asd_execution']['complete']
        assert [cell.execution_count for cell in cells] == list(range(1, len(cells) + 1))
        assert not any(output.output_type == 'error' for cell in cells for output in cell.outputs)
        notebooks[path.name] = digest(path)
    # Earlier audits own the historical notebook hashes; never rewrite them.
    for folder in (study.RUN, refit.RUN):
        old = study.read_json(folder / 'audit.json')['notebooks']
        for name, record in old.items():
            if notebooks[name] != record['sha256']:
                raise ValueError('Historical notebook changed: ' + name)
    numeric = refit.numeric_parity()
    assert numeric['native']['class_mismatches'] == 0
    assert numeric['native']['max_probability_error'] <= 2e-12
    active=json.loads((ROOT/'ai/edge_firmware/include/model_generated_shared_active.json').read_text())
    if digest(ROOT/'ai/edge_firmware/include/model_generated_shared_v2.h')!=active['header_sha256']:
        raise ValueError('Active selected header differs')
    return {'status': 'PASS', 'model_sha256': active['model_sha256'],
            'model_version':active['model_version'],'historical_model_sha256':lock['model_sha256'],
            'frozen_files_verified': len(checked), 'notebooks_verified': len(notebooks),
            'authorized_runtime_changes': changes, 'production_changed': True,
            'historical_reports_rewritten': False, 'fresh_accuracy_claim': False}


if __name__ == '__main__':
    print(json.dumps(audit(), indent=2))
