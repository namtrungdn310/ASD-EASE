"""Package a locked numerical export for firmware; never trains or changes recipes."""
from pathlib import Path
import hashlib
import json

ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'ai/models/shared-stress-study-final-refit-v1'
EXPECTED='41ac57b18d37b5c2fbc7015604650b34167f8da2b530e5e13f26fea47d87cb90'

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    lock=json.loads((RUN/'refit.lock.json').read_text())
    if lock['model_sha256']!=EXPECTED or sha(RUN/'model.joblib')!=EXPECTED:
        raise ValueError('Final refit model hash differs')
    evidence=json.loads((RUN/'numeric-parity.json').read_text())
    source=RUN/'native/candidate_forest.h'
    hashes={key.replace('\\','/'):value for key,value in evidence['outputs_sha256'].items()}
    if hashes['native/candidate_forest.h']!=sha(source):
        raise ValueError('Native export hash differs')
    target=ROOT/'ai/edge_firmware/include/model_generated_shared_v1.h'
    text=source.read_text(encoding='utf-8').replace('namespace candidate {','namespace shared_model {').replace(
        '// OFFLINE CANDIDATE ONLY. This is NOT the production 36-feature firmware model.',
        '// Derived from locked shared_stress_all15_wesad_refit_v1; see adjacent manifest.')
    target.write_text(text,encoding='utf-8',newline='\n')
    manifest={'model_version':'shared_stress_all15_wesad_refit_v1','feature_version':'shared-stress-1hz-v1',
        'model_sha256':EXPECTED,'refit_lock_sha256':sha(RUN/'refit.lock.json'),'native_source_sha256':sha(source),
        'header_sha256':sha(target),'input_features':32,'internal_inputs':39,'threshold':lock['threshold'],
        'independent_test_available':False,'recipe_changed':False,'training_performed':False}
    target.with_suffix('.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print('Packaged locked shared32 numerical evaluator; no training or raw-data export')

if __name__=='__main__':main()
