"""Audit all-data fit and numeric export; does not report training accuracy."""
from pathlib import Path
import json
import sys

import nbformat
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'ai'))
from src.models import final_refit as f
from src.models import shared_stress_study as study


def audit():
    plan=f.check_plan()
    lock=f.verify_refit()
    bundle=f.load_model()
    report=study.read_json(f.RUN/'refit_report.json')
    X,y,rows=f.load_all()
    assert len(X)==len(y)==len(rows)==plan['training_rows']==report['rows_fitted']
    assert study.sha(study.packed([r['window_id'] for r in rows]))==report['fit_window_ids_sha256']
    assert bundle['feature_names']==plan['feature_names']==list(study.FEATURES)
    assert bundle['threshold']==plan['selection']['threshold']==lock['threshold']
    assert bundle['calibration'] is None and not report['new_threshold_search']
    imputer=bundle['pipeline'].named_steps['imputer']
    np.testing.assert_allclose(imputer.statistics_,np.nanmedian(X,axis=0),rtol=0,atol=1e-12)
    model=bundle['pipeline'].named_steps['model']
    assert model.n_jobs==1
    assert len(model.estimators_)==plan['selection']['spec']['params']['n_estimators']
    weights=study.training_weights(y,rows)
    # ExtraTrees does not bootstrap; all trees must have received all weighted fit rows.
    for tree in model.estimators_:
        np.testing.assert_allclose(tree.tree_.weighted_n_node_samples[0],weights.sum(),rtol=1e-12)
    assert not report['accuracy_on_training_data_reported'] and not report['independent_accuracy_claim']
    assert plan['historical_test_consumed_for_fit'] and not lock['independent_test_available']
    numeric=f.numeric_parity()  # Existing native artifacts are hash-checked, not re-exported.
    assert numeric['numeric_parity_only_not_model_accuracy']
    assert numeric['native']['fixture_rows']==len(X)+513
    assert numeric['native']['class_mismatches']==0 and numeric['native']['max_probability_error']<=2e-12
    assert not numeric['firmware_flashed'] and not numeric['full_feature_extractor_ported']
    history=f.verify_preserved_history()
    notebooks={}
    for path in sorted((ROOT/'ai/notebooks').glob('*.ipynb')):
        if not 7<=int(path.name[:2])<=13:continue
        n=nbformat.read(path,as_version=4);nbformat.validate(n)
        cells=[c for c in n.cells if c.cell_type=='code']
        assert n.metadata['asd_execution']['complete']
        assert [c.execution_count for c in cells]==list(range(1,len(cells)+1))
        assert not any(o.output_type=='error' for c in cells for o in c.outputs)
        notebooks[path.name]={'executed_code_cells':len(cells),'sha256':study.sha(path.read_bytes())}
    old=study.read_json(study.RUN/'audit.json')['notebooks']
    assert all(notebooks[name]['sha256']==saved['sha256'] for name,saved in old.items())
    result={'status':'PASS','model_version':bundle['model_version'], 'rows_fitted':len(y),
        'feature_count':X.shape[1], 'effective_features':report['effective_feature_count'],
        'original_partitions_preserved':True, 'historical_test_consumed_for_final_fit':True,
        'fresh_accuracy_claim':False,'threshold_changed':False, 'native_parity_pass':True,
        'protected_history':history, 'production_changed':False, 'notebooks':notebooks,
        'total_executed_code_cells':sum(v['executed_code_cells'] for v in notebooks.values()),
        'next_step':'Verify the complete shared32 feature pipeline before firmware integration'}
    study.write_json(f.RUN/'audit.json',result)
    return result


if __name__=='__main__':
    result=audit()
    print(json.dumps({k:v for k,v in result.items() if k!='notebooks'},ensure_ascii=False,indent=2))
