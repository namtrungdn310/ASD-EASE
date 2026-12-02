"""Audit completed notebook study without training, scoring alternatives or refitting."""
from pathlib import Path
import json
import shutil
import sys

import nbformat
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'ai'))
sys.path.insert(0, str(ROOT))
from src.models import shared_stress_study as study
from scripts.split_shared_features import verify as verify_split


def audit():
    run = study.RUN
    lock = study.verify_lock(run)
    plan = study.check_run(run)
    split = verify_split(Path(plan['split_path']))
    X, y, rows = study.load_partition('train')
    count = np.zeros(len(y),dtype=int)
    groups = study.group_ids(rows)
    for train, held in study.folds(X,y,rows):
        assert not set(groups[train]) & set(groups[held])
        count[held] += 1
    assert np.all(count == 1)
    for spec in study.specifications():
        folder = run / 'cv' / spec['name']
        report = study.read_json(folder / 'result.json')
        assert report['spec'] == spec
        assert study.sha((folder/'oof.npy').read_bytes()) == report['oof_sha256']
        assert np.isfinite(np.load(folder/'oof.npy',allow_pickle=False)).all()
        assert len(report['folds']) == 5
        for fold in report['folds']:
            assert not set(fold['train_groups']) & set(fold['held_groups'])
            assert fold['imputer_fit_rows'] == fold['train_rows'] and not fold['preprocessing_fit_on_held']
    for winner in study.family_winners():
        name = winner['spec']['name']
        result = study.read_json(run/'finalists'/name/'validation.json')
        assert result['fit_partition'] == 'train' and result['fit_rows'] == len(y)
        assert result['calibration_train_only'] and not result['validation_used_in_fit']
        assert study.sha((run/'finalists'/name/'model.joblib').read_bytes()) == result['model_sha256']
    test = study.read_json(run/'test_report.json')
    assert test['selection_lock_sha256'] == study.sha((run/'selection.lock.json').read_bytes())
    assert study.sha((run/'test_prob.npy').read_bytes()) == test['prediction_sha256']
    assert not test['test_used_for_fit'] and not test['reselection_after_test']
    assert study.read_json(run/'test_access.json')['selection_lock_sha256'] == test['selection_lock_sha256']
    notebooks, cell_count = {}, 0
    for path in sorted((ROOT/'ai/notebooks').glob('*.ipynb')):
        if int(path.name[:2]) < 7: continue
        document = nbformat.read(path,as_version=4)
        nbformat.validate(document)
        cells = [c for c in document.cells if c.cell_type == 'code']
        assert document.metadata['asd_execution']['complete']
        assert [c.execution_count for c in cells] == list(range(1,len(cells)+1))
        assert not any(output.output_type=='error' for cell in cells for output in cell.outputs)
        notebooks[path.name] = {'executed_cells':len(cells),'sha256':study.sha(path.read_bytes())}
        cell_count += len(cells)
    native = study.read_json(run/'native-candidate-report.json')
    assert native['selection_lock_sha256'] == test['selection_lock_sha256']
    assert native['native']['class_mismatches'] == 0 and native['native']['max_probability_error'] < 2e-12
    assert study.sha((run/'native-candidate/candidate_forest.h').read_bytes()) == native['native']['header_sha256']
    assert not native['locked_model_modified'] and not native['deployment_ready']
    # Archive the exact study source for later review, without changing its plan.
    archive = run/'recipe'
    archive.mkdir(exist_ok=True)
    for source in (ROOT/'ai/src/models/shared_stress_study.py', ROOT/'ai/src/models/portable_forest.py'):
        destination = archive/source.name
        if destination.exists() and destination.read_bytes() != source.read_bytes():
            raise ValueError('Frozen recipe differs; preserve the existing study')
        if not destination.exists(): shutil.copyfile(source,destination)
    decision = {'status':'NOT_ACCEPTED_FOR_PRODUCTION', 'selected':lock['selected'],
        'reason':'The single held-out THCS stress window was missed; overall false-positive rate remains about 20%; no measured ESP end-to-end validation',
        'test_field_positive_windows':test['selected_report']['by_cohort']['field']['positive'],
        'test_field_stress_recall':test['selected_report']['by_cohort']['field']['stress_recall'],
        'model_or_threshold_changed_after_test':False,'production_unchanged':True,
        'next':'Audit device-domain feature/label transfer and collect more independent stress participants; future model changes require a fresh holdout protocol'}
    study.write_json(run/'review_decision.json',decision)
    result = {'status':'PASS', 'notebooks':notebooks,'executed_code_cells':cell_count,
        'training_configurations':len(study.specifications()),'grouped_folds_per_configuration':5,
        'split_audit':split['protocol']['audit'],'no_preprocessing_fit_on_validation_or_test':True,
        'selection_locked_before_test':True,'model_or_threshold_refit_after_test':False,
        'native_parity':native['native'],'deployment_ready':False,'review_decision':decision['status']}
    study.write_json(run/'audit.json',result)
    print(json.dumps({key:result[key] for key in ('status','executed_code_cells','training_configurations','grouped_folds_per_configuration','deployment_ready','review_decision')},indent=2))
    return result


if __name__=='__main__': audit()
