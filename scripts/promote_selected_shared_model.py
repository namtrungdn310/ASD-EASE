"""Package the newly locked model; never modifies the historical Extra Trees export."""
from pathlib import Path
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'ai'))
from src.models import family_selection_v2 as selection, selected_model_export as export


def main():
    import joblib
    run=selection.RUN;lock=export.verify(run)
    parity=json.loads((run/'final/parity.json').read_text())
    if parity['model_sha256']!=lock['model_sha256'] or parity['native']['class_mismatches']:
        raise ValueError('Parity does not match selected model')
    source=run/'final/native'/parity['native']['header']
    if selection.sha(source.read_bytes())!=parity['native']['header_sha256']:
        raise ValueError('Native evaluator differs')
    bundle=joblib.load(run/'final/model.joblib')
    directory=ROOT/'ai/edge_firmware/include'
    target=directory/'model_generated_shared_v2.h'
    text=source.read_text(encoding='utf-8').replace('namespace candidate {','namespace shared_model_v2 {')
    text=text.replace('// Shared32 logistic evaluator;',f'// Locked {bundle["model_version"]};')
    target.write_text(text,encoding='utf-8',newline='\n')
    pipe=bundle['pipeline'];imputer=pipe.named_steps['imputer']
    manifest={'format':'active-shared-model-v2','model_version':bundle['model_version'],
        'family':bundle['spec']['family'],'spec':bundle['spec'],'feature_version':bundle['feature_version'],
        'input_features':32,'internal_inputs':32+len(imputer.indicator_.features_),
        'class_threshold':bundle['threshold'],'probability':'raw; no remapping',
        'policy_version':'shared-alert-v2','policy_thresholds_unchanged':True,
        'model_sha256':lock['model_sha256'],'header_sha256':selection.sha(target.read_bytes()),
        'selection_lock_sha256':selection.sha((run/'selection.lock.json').read_bytes()),
        'refit_lock_sha256':selection.sha((run/'final/refit.lock.json').read_bytes()),
        'native_parity':parity['native'],'independent_test_available':False,
        'medians':imputer.statistics_.tolist(),'indicators':imputer.indicator_.features_.astype(int).tolist()}
    if manifest['family']=='logistic':
        scaler=pipe.named_steps['scaler'];model=pipe.named_steps['model']
        manifest['linear']={'coefficients':model.coef_[0].tolist(),'intercept':float(model.intercept_[0]),
                            'means':scaler.mean_.tolist(),'scales':scaler.scale_.tolist()}
    selection.write(directory/'model_generated_shared_active.json',manifest)
    active='''#pragma once
// One active shared32 evaluator. Historical model remains an explicit rollback.
#ifndef ASD_SHARED_MODEL_V1
#define ASD_SHARED_MODEL_V1 0
#endif
#if ASD_SHARED_MODEL_V1
#include "model_generated_shared_v1.h"
namespace active_shared_model {
inline constexpr const char* kModelVersion="shared_stress_all15_wesad_refit_v1";
inline constexpr double kClassThreshold=.44;
inline double predict(const double* x){return shared_model::predict(x);}
inline unsigned table_bytes(){return shared_model::table_bytes();}
}
#else
#include "model_generated_shared_v2.h"
namespace active_shared_model {
inline constexpr const char* kModelVersion="VERSION";
inline constexpr double kClassThreshold=THRESHOLD;
inline double predict(const double* x){return shared_model_v2::predict(x);}
inline unsigned table_bytes(){return shared_model_v2::table_bytes();}
}
#endif
'''.replace('VERSION',bundle['model_version']).replace('THRESHOLD',format(bundle['threshold'],'.17g'))
    (directory/'shared_model_active.h').write_text(active,encoding='utf-8',newline='\n')
    report=json.loads((run/'comparison.json').read_text())
    protected=[p for p in sorted((ROOT/'ai/notebooks').glob('*.ipynb')) if 7<=int(p.name[:2])<=14]
    protected += [directory/'model_generated_shared_v1.h',directory/'model_generated_shared_v1.json',
        directory/'processing/shared_features.h',directory/'processing/hr_stability.h',
        directory/'MAX30102Sensor.h',directory/'GSRSensor.h',directory/'MPU6050Sensor.h',
        ROOT/'ai/edge_firmware/src/sensors/MAX30102Sensor.cpp',
        ROOT/'ai/edge_firmware/src/sensors/GSRSensor.cpp',ROOT/'ai/edge_firmware/src/sensors/MPU6050Sensor.cpp',
        directory/'sensor_config.h',directory/'pins.h']
    if not all(p.is_file() for p in protected):raise ValueError('Protected source missing')
    public={'format':report['format'],'rows':report['rows'],'components':report['components'],
        'selected_family':report['selected_family'],'selection_reason':report['selection_reason'],
        'primary_scores':report['primary_scores'],'paired_bootstrap':report['paired_bootstrap'],
        'independent_test_claim':False,'protocol_sha256':selection.sha(selection.CONTRACT.read_bytes()),
        'source_plan_sha256':selection.sha((run/'plan.json').read_bytes()),
        'comparison_sha256':selection.sha((run/'comparison.json').read_bytes()),
        'protected_files_sha256_lf':{p.relative_to(ROOT).as_posix():selection.sha(p.read_bytes().replace(b'\r\n',b'\n')) for p in protected},
        'repeats':[{ 'seed':r['seed'],**{f:{'overall':r[f]['metrics']['overall'],
            'by_cohort':r[f]['metrics']['by_cohort'],
            'policy_overall':r[f]['policy_replay']['binary_attention_metrics']['overall'],
            'policy_group_balanced_accuracy':r[f]['policy_replay']['binary_attention_metrics']['cohort_equal_participant_balanced_accuracy'],
            'potential_high_pairs':r[f]['policy_replay']['potential_high_pairs']} for f in selection.FAMILIES}} for r in report['repeats']],
        'selected_export':{k:v for k,v in parity.items() if k!='model_sha256'},
        'alternative_cost':json.loads((run/'alternative/cost.json').read_text()),
        'model_version':bundle['model_version'],'class_threshold':bundle['threshold'],
        'fit_rows':json.loads((run/'plan.json').read_text())['rows'],
        'baseline_cost':json.loads((run/'baseline/cost.json').read_text()),
        'application_policy':'shared-alert-v2; unchanged'}
    selection.write(ROOT/'docs/ml/20-MODEL-SELECTION-RESULTS.json',public)
    print('Packaged',bundle['model_version'],'threshold',bundle['threshold'],'without modifying shared_v1 or raw data')


if __name__=='__main__':main()
