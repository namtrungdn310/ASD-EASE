"""Synthetic fixtures only. Never commit participant names or health metadata."""
import copy
import json
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT)) if str(ROOT) not in sys.path else None
from scripts import apply_dataset_annotations as tool


def fixture():
    batches=[]
    for n, subject in enumerate(('OLD_A','FIELD_001','FIELD_011'),1):
        samples=[{'timestamp_ms':n*100000+i*1000,'hr_bpm':80.0,'gsr_raw':1800,'gsr_delta':None,
                  'ax':0.0,'ay':0.0,'az':9.81,'gx':0.0,'gy':0.0,'gz':0.0} for i in range(4)]
        batches.append({'batch_number':n,'saved_at':'2026-12-02','device_id':'TEST_DEVICE','subject_id':subject,
                        'session_id':'TEST_SESSION','label':0,'context':'rest','sample_count':4,
                        'window_count':1,'duration_seconds':4,'window_start_ms':samples[0]['timestamp_ms'],
                        'window_end_ms':samples[-1]['timestamp_ms'],'samples':samples})
    source=b''.join(tool.packed(b) for b in batches)
    notes={'format':tool.FORMAT,'mapping_status':'confirmed','source_sha256':tool.sha(source),
           'participants':{'OLD_A':{'cohort':'legacy'},'FIELD_001':{'cohort':'field','reported_sex':'male'},
                           'FIELD_011':{'cohort':'field','reported_sex':'unknown'}},
           'label_changes':[{'batch_number':3,'subject_id':'FIELD_011','expected_label':0,'expected_context':'rest',
                             'label':1,'context':'stress_mild','evidence':'owner field note'}]}
    return source,notes


def test_only_explicit_target_changes_and_metadata_is_not_a_feature():
    source,notes=fixture()
    output,report=tool.apply(source,notes)
    original=[json.loads(x) for x in source.splitlines()]
    corrected=[json.loads(x) for x in output.splitlines()]
    assert original[:2]==corrected[:2]
    assert corrected[2]['label']==1 and corrected[2]['context']=='stress_mild'
    original[2]['label'],original[2]['context']=1,'stress_mild'
    assert original==corrected
    assert report['cohorts']['field']==['FIELD_001','FIELD_011']
    assert not report['metadata_used_as_model_features']


@pytest.mark.parametrize('case',['pending','hash','unknown_person','wrong_label','boolean_label','repeated','context','no_evidence','missing_person'])
def test_ambiguous_or_stale_edits_fail_closed(case):
    source,notes=fixture()
    change=notes['label_changes'][0]
    if case=='pending': notes['mapping_status']='pending'
    elif case=='hash': notes['source_sha256']='0'*64
    elif case=='unknown_person': change['subject_id']='FIELD_012'
    elif case=='wrong_label': change['expected_label']=1
    elif case=='boolean_label': change['expected_label']=False
    elif case=='repeated': notes['label_changes'].append(copy.deepcopy(change))
    elif case=='context': change['context']='rest'
    elif case=='no_evidence': change['evidence']=''
    elif case=='missing_person': del notes['participants']['OLD_A']
    with pytest.raises(ValueError): tool.apply(source,notes)


def test_bundle_is_reproducible_preserves_source_and_detects_corruption(tmp_path):
    source,notes=fixture()
    src=tmp_path/'source.jsonl'; src.write_bytes(source)
    annotation=tmp_path/'notes.json'; annotation.write_bytes(tool.packed(notes))
    output=tmp_path/'bundle'
    report,created=tool.write_bundle(src,annotation,output)
    assert created and src.read_bytes()==source
    assert tool.verify(output)==report
    files={str(p.relative_to(output)):(p.read_bytes(),p.stat().st_mtime_ns) for p in output.rglob('*') if p.is_file()}
    assert tool.write_bundle(src,annotation,output)==(report,False)
    assert files=={str(p.relative_to(output)):(p.read_bytes(),p.stat().st_mtime_ns) for p in output.rglob('*') if p.is_file()}
    assert len((output/'cohorts/field_raw_captures.jsonl').read_bytes().splitlines())==2
    cohort=output/'cohorts/field_raw_captures.jsonl'
    original_cohort=cohort.read_bytes()
    cohort.write_bytes((output/'cohorts/legacy_raw_captures.jsonl').read_bytes())
    with pytest.raises(ValueError): tool.verify(output)
    cohort.write_bytes(original_cohort)
    with (output/'raw_captures.jsonl').open('ab') as handle: handle.write(b'\n')
    with pytest.raises(ValueError): tool.verify(output)
