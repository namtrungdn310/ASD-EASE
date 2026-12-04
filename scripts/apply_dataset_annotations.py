"""Apply explicit field-note corrections without overwriting participant source data.

Annotations contain local participant metadata and must stay out of Git. Mapping
must be confirmed; every label edit identifies a source batch and expected values.
"""
from __future__ import annotations

import argparse
import copy
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

try:
    from scripts.rebuild_device_dataset import decode_json, packed, read_batches
except ModuleNotFoundError:
    from rebuild_device_dataset import decode_json, packed, read_batches

FORMAT = 'asd-field-annotations-v1'
ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
CONTEXT_LABEL = {'rest': 0, 'active': 0, 'stress_mild': 1, 'stress_high': 1}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def apply(source: bytes, annotations: dict) -> tuple[bytes, dict]:
    if annotations.get('format') != FORMAT:
        raise ValueError('Unsupported annotation format')
    if annotations.get('mapping_status') != 'confirmed':
        raise ValueError('Participant ID mapping is pending; source labels are unchanged')
    if annotations.get('source_sha256') != sha(source):
        raise ValueError('Source checksum differs; do not apply notes to another export')
    originals = read_batches(source)
    batches = {b['batch_number']: copy.deepcopy(b) for _, b in originals}
    subjects = {b['subject_id'] for b in batches.values()}
    participants = annotations.get('participants')
    if not isinstance(participants, dict) or set(participants) != subjects:
        raise ValueError('Describe every source subject ID exactly once; no automatic aliases')
    for subject, metadata in participants.items():
        if not ID.fullmatch(subject) or not isinstance(metadata, dict):
            raise ValueError('Invalid participant metadata')
        if metadata.get('cohort') not in {'field', 'legacy', 'unresolved'}:
            raise ValueError('Participant cohort must be explicit')
        if metadata.get('reported_sex') not in {None, 'male', 'female', 'unknown'}:
            raise ValueError('Use only explicitly reported sex; leave others unknown')
    changes = annotations.get('label_changes')
    if not isinstance(changes, list):
        raise ValueError('label_changes must be a list')
    affected = set()
    audit = []
    for change in changes:
        batch_id = change.get('batch_number')
        if type(batch_id) is not int or batch_id not in batches or batch_id in affected:
            raise ValueError('Unknown or repeated batch correction')
        batch = batches[batch_id]
        if type(change.get('expected_label')) is not int:
            raise ValueError('Expected label must be an explicit integer, not a boolean')
        expected = (change.get('subject_id'), change.get('expected_label'), change.get('expected_context'))
        if (batch['subject_id'], batch['label'], batch['context']) != expected:
            raise ValueError('Correction does not match the expected source person/label/context')
        label, context = change.get('label'), change.get('context')
        if type(label) is not int or CONTEXT_LABEL.get(context) != label:
            raise ValueError('New binary label and context disagree')
        if not isinstance(change.get('evidence'), str) or not change['evidence'].strip():
            raise ValueError('An explicit field-note source is required')
        affected.add(batch_id)
        # Only label/context are changed. Names, diagnosis and sex never enter features.
        batch['label'], batch['context'] = label, context
        audit.append({**change, 'sample_count': len(batch['samples'])})
    output = b''.join(packed(batches[b['batch_number']]) for _, b in originals)
    read_batches(output)
    label_counts = Counter(str(b['label']) for b in batches.values())
    sample_counts = Counter()
    for batch in batches.values(): sample_counts[str(batch['label'])] += len(batch['samples'])
    report = {
        'format': FORMAT, 'source_sha256': sha(source), 'annotated_sha256': sha(output),
        'annotations_sha256': sha(packed(annotations)), 'changes': audit,
        'batch_count': len(batches), 'subject_code_count': len(subjects),
        'batch_labels': dict(label_counts), 'sample_labels': dict(sample_counts),
        'cohorts': {cohort: sorted(k for k, v in participants.items() if v['cohort'] == cohort)
                    for cohort in ('field', 'legacy', 'unresolved')},
        'participant_identity_across_cohorts_verified': False,
        'metadata_used_as_model_features': False,
    }
    report['cohort_raw_sha256'] = {
        cohort: sha(cohort_raw(output, subject_ids))
        for cohort, subject_ids in report['cohorts'].items() if subject_ids
    }
    return output, report


def cohort_raw(data: bytes, subjects: list[str]) -> bytes:
    wanted = set(subjects)
    return b''.join(packed(b) for _, b in read_batches(data) if b['subject_id'] in wanted)


def verify(output: Path) -> dict:
    output = output.resolve()
    source = (output / 'source_raw_captures.jsonl').read_bytes()
    annotations = decode_json((output / 'field_annotations.local.json').read_bytes())
    raw, report = apply(source, annotations)
    if (output / 'raw_captures.jsonl').read_bytes() != raw:
        raise ValueError('Annotated raw does not match the original and explicit corrections')
    if decode_json((output / 'annotation_manifest.json').read_bytes()) != report:
        raise ValueError('Annotation manifest does not match the recomputed audit')
    for cohort in report['cohort_raw_sha256']:
        actual=(output / 'cohorts' / f'{cohort}_raw_captures.jsonl').read_bytes()
        if actual != cohort_raw(raw, report['cohorts'][cohort]):
            raise ValueError('Cohort export does not match the explicit participant mapping')
    return report


def write_bundle(source: Path, annotations: Path, output: Path) -> tuple[dict, bool]:
    source, annotations, output = source.resolve(), annotations.resolve(), output.resolve()
    data = source.read_bytes()
    notes = decode_json(annotations.read_bytes())
    raw, manifest = apply(data, notes)
    if output.exists():
        if verify(output) != manifest:
            raise ValueError('Output contains a different annotation bundle; choose a new directory')
        return manifest, False
    if source.is_relative_to(output) or annotations.is_relative_to(output):
        raise ValueError('Output cannot contain or replace an input')
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.annotation-', dir=output.parent)).resolve()
    try:
        (stage / 'source_raw_captures.jsonl').write_bytes(data)
        (stage / 'field_annotations.local.json').write_bytes(packed(notes))
        (stage / 'raw_captures.jsonl').write_bytes(raw)
        (stage / 'annotation_manifest.json').write_bytes(packed(manifest))
        (stage / 'cohorts').mkdir()
        for cohort in manifest['cohort_raw_sha256']:
            (stage / 'cohorts' / f'{cohort}_raw_captures.jsonl').write_bytes(cohort_raw(raw, manifest['cohorts'][cohort]))
        verify(stage)
        stage.rename(output)
    finally:
        if stage.exists():
            if stage.parent != output.parent or not stage.name.startswith('.annotation-'):
                raise ValueError('Unexpected staging directory')
            shutil.rmtree(stage)
    return manifest, True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--annotations', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--verify', type=Path)
    args = parser.parse_args()
    try:
        if args.verify: report, created = verify(args.verify), False
        else:
            if not all((args.source, args.annotations, args.output)):
                parser.error('--source, --annotations and --output are required')
            report, created = write_bundle(args.source, args.annotations, args.output)
        print(json.dumps({'created': created, **report}, ensure_ascii=True, indent=2))
    except (ValueError, TypeError, OSError, KeyError) as exc:
        parser.exit(1, f'Annotation not applied: {exc}\n')


if __name__ == '__main__': main()
