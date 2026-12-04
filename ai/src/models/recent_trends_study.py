"""Paired nested GroupCV of a 60s model with causal recent-trend inputs."""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
import json

import numpy as np

from src.feature_extraction import recent_trends as feature
from src.models import family_selection_v2 as paired, final_refit, shared_stress_study as study
from src.models import recovery_window_study as recovery
from src.models import hr_continuation_study as source_review
from src.models.stable_threshold import select_threshold

ROOT = study.ROOT
SOURCE = recovery.SOURCE
CONTRACT = ROOT / 'contracts/recent_trends_study_v1.json'
RUN = ROOT / 'models/shared-stress-study-recent50-v1'


def config():
    return json.loads(CONTRACT.read_bytes())


def begin():
    X, y, rows = final_refit.load_all()
    groups = study.group_ids(rows)
    manifest = json.loads((SOURCE / 'manifest.json').read_bytes())
    for name in ('observations.jsonl', 'segments.jsonl'):
        if recovery.digest(SOURCE / name) != manifest['outputs_sha256'][name]:
            raise ValueError('Changed observation source')
    plan = {'format': config()['format'], 'config': config(), 'rows': len(y),
        'feature_names': list(feature.FEATURES), 'protected': recovery.protected(),
        'dependencies': {str(p): recovery.digest(p) for p in (
            CONTRACT, __file__, feature.__file__, paired.__file__, study.__file__, source_review.__file__)},
        'parent_plan_sha256': recovery.digest(paired.RUN / 'plan.json'),
        'X32_sha256': paired.sha(np.asarray(X, dtype='<f8').tobytes()),
        'y_sha256': paired.sha(np.asarray(y, dtype='<i8').tobytes()),
        'rows_sha256': paired.sha(paired.packed(rows)),
        'independent_test_claim': False, 'production_changed': False}
    path = RUN / 'plan.json'
    if path.exists() and json.loads(path.read_bytes()) != plan:
        raise ValueError('Frozen run differs; use a new version instead of overwriting evidence')
    paired.write(path, plan)
    return X, y, rows, groups


def prepare():
    X, y, windows, _ = begin()
    segments = {recovery.segment_key(r): r for r in (
        json.loads(line) for line in (SOURCE / 'segments.jsonl').read_text(encoding='utf-8').splitlines())}
    by_segment, by_recording = defaultdict(list), defaultdict(list)
    with (SOURCE / 'observations.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            if 'segment_id' in row:
                by_segment[recovery.segment_key(row)].append(row)
            else:
                by_recording[tuple(str(row[k]) for k in ('source', 'subject_id', 'recording_id'))].append(row)
    ends = {}
    for key, values in list(by_segment.items()) + list(by_recording.items()):
        ticks = np.array([v['end_ms'] for v in values])
        if np.any(np.diff(ticks) <= 0):
            raise ValueError('Non-monotonic source')
        ends[key] = ticks
    # Reproduce WESAD's existing HR support rule at annotation transitions.
    # Its published HR covers the preceding 10 seconds; crossing the segment
    # boundary is missing in the frozen 32-feature source, not a valid HR bin.
    prepared_segments = {}
    for key, segment in segments.items():
        recording = by_segment[key] if key in by_segment else by_recording[key[:3]]
        selected = source_review.segment_inputs(segment, recording)
        prepared_segments[key] = selected
        ends[key] = np.array([r['end_ms'] for r in selected])
    values = []
    for row in windows:
        key = recovery.segment_key(row)
        segment = segments[key]
        if row['window_start_ms'] < segment['start_ms'] or row['window_end_ms'] > segment['end_ms']:
            raise ValueError('Window crosses its annotation segment')
        observations = prepared_segments[key]
        left, right = np.searchsorted(ends[key], [row['window_start_ms'], row['window_end_ms']], side='right')
        result = feature.extract(observations[left:right], row['window_start_ms'], row['window_end_ms'])
        values.append([np.nan if result[name] is None else result[name] for name in feature.FEATURES])
    X50 = np.asarray(values, dtype=float)
    np.testing.assert_allclose(X50[:, :32], X, atol=1e-10, rtol=1e-10, equal_nan=True)
    np.savez_compressed(RUN / 'features.npz', X50=X50)
    report = {'rows': len(y), 'features': X50.shape[1], 'original32_reproduction': 'PASS',
        'future_observations': 0, 'cross_segment_windows': 0,
        'feature_cache_sha256': recovery.digest(RUN / 'features.npz'),
        'additional_missing_counts': {k: int(np.isnan(X50[:, 32 + i]).sum()) for i, k in enumerate(feature.EXTRA_FEATURES)}}
    paired.write(RUN / 'preparation.json', report)
    return report


def tune(X, y, rows, groups, seed):
    folds = paired.group_folds(X, y, rows, groups, config()['inner_folds'], seed)
    results = []
    for c in config()['lr_c']:
        spec = {'name': f'recent50_lr_c{c}', 'family': 'logistic', 'params': {'C': c}}
        p = np.zeros(len(y))
        for train, held in folds:
            pipe = paired.fit(spec, X[train], y[train], [rows[i] for i in train], seed)
            p[held] = paired.predict(pipe, X[held])
        threshold, rank = select_threshold(y, p, rows, paired.protocol()['thresholds'])
        results.append({'spec': spec, 'threshold': threshold, 'rank': rank,
            'metrics': paired.metrics(y, p, rows, threshold)})
    def rank(item):
        score = item['rank']
        return (Fraction(score['cohort_person_ba_exact']), Fraction(score['stress_f2_exact']),
            Fraction(score['macro_f1_exact']), -item['metrics']['overall']['brier'])
    return max(results, key=rank), results


def outer(seed, fold):
    X32, y, rows, groups = begin()
    path = RUN / 'outer' / f'{seed}-{fold}.json'
    if path.exists():
        saved = json.loads(path.read_bytes())
        if recovery.digest(path.with_suffix('.npz')) != saved['predictions_sha256']:
            raise ValueError('Changed outer checkpoint')
        return saved
    if recovery.digest(RUN / 'features.npz') != json.loads((RUN / 'preparation.json').read_bytes())['feature_cache_sha256']:
        raise ValueError('Changed feature cache')
    X50 = np.load(RUN / 'features.npz')['X50']
    parent = paired.RUN / 'outer' / f'{seed}-{fold}.json'
    meta = json.loads(parent.read_bytes())
    if recovery.digest(parent.with_suffix('.npz')) != meta['predictions_sha256']:
        raise ValueError('Changed baseline checkpoint')
    original = np.load(parent.with_suffix('.npz'))
    held = original['held']
    train = np.setdiff1d(np.arange(len(y)), held)
    audit = paired.audit_split(rows, groups, train, held)
    if audit != meta['split_audit']:
        raise ValueError('Parent grouping differs')
    chosen, candidates = tune(X50[train], y[train], [rows[i] for i in train], groups[train], seed + 101)
    pipe = paired.fit(chosen['spec'], X50[train], y[train], [rows[i] for i in train], seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path.with_suffix('.npz'), held=held, baseline=original['logistic'],
        recent50=paired.predict(pipe, X50[held]))
    report = {'seed': seed, 'fold': fold, 'audit': audit, 'chosen': chosen,
        'baseline_threshold': meta['families']['logistic']['threshold'],
        'candidates': candidates, 'predictions_sha256': recovery.digest(path.with_suffix('.npz'))}
    paired.write(path, report)
    print(f'Seed {seed}, fold {fold + 1}/5: C={chosen["spec"]["params"]["C"]}, held={len(held)}', flush=True)
    return report


def onset_comparison(rows, y, baseline, candidate, threshold):
    sequences = defaultdict(list)
    for i, row in enumerate(rows):
        sequences[recovery.segment_key(row)].append(i)
    delays = []
    matched, baseline_events = 0, 0
    for ids in sequences.values():
        ordered = sorted(ids, key=lambda i: rows[i]['window_end_ms'])
        chunks, chunk, last = [], [], None
        for i in ordered:
            end = rows[i]['window_end_ms']
            if last is not None and end - last != 10000:
                chunks.append(chunk)
                chunk = []
            chunk.append(i)
            last = end
        if chunk:
            chunks.append(chunk)
        for part in chunks:
            b = next((rows[i]['window_end_ms'] for i in part if y[i] == 1 and baseline[i] >= threshold), None)
            if b is None:
                continue
            baseline_events += 1
            c = next((rows[i]['window_end_ms'] for i in part if y[i] == 1 and candidate[i] >= threshold), None)
            if c is not None:
                delays.append((c - b) / 1000)
                if c - b <= config()['maximum_first_stress_onset_delay_ms']:
                    matched += 1
    return {'baseline_segments_with_onset': baseline_events, 'retained_within_10s': matched,
        'retention': matched / baseline_events if baseline_events else None,
        'matched_delay_seconds_median': float(np.median(delays)) if delays else None,
        'scope': 'First positive-window threshold crossing per contiguous labeled segment; not physiological event onset.'}


def evaluate():
    _, y, rows, _ = begin()
    cfg = config()
    repeats, failures = [], []
    for seed in cfg['repeat_seeds']:
        baseline, candidate, bt, ct = (np.full(len(y), np.nan) for _ in range(4))
        assigned = np.zeros(len(y), dtype=int)
        for fold in range(cfg['outer_folds']):
            path = RUN / 'outer' / f'{seed}-{fold}.json'
            meta = json.loads(path.read_bytes())
            if recovery.digest(path.with_suffix('.npz')) != meta['predictions_sha256']:
                raise ValueError('Outer checkpoint differs')
            data = np.load(path.with_suffix('.npz'))
            held = data['held']
            assigned[held] += 1
            baseline[held], candidate[held] = data['baseline'], data['recent50']
            bt[held], ct[held] = meta['baseline_threshold'], meta['chosen']['threshold']
        if not np.all(assigned == 1) or not all(np.isfinite(x).all() for x in (baseline, candidate, bt, ct)):
            raise ValueError('Incomplete paired predictions')
        bm, cm = paired.metrics(y, baseline, rows, bt), paired.metrics(y, candidate, rows, ct)
        if cm['cohort_equal_participant_balanced_accuracy'] < bm['cohort_equal_participant_balanced_accuracy'] - cfg['maximum_balanced_accuracy_drop']:
            failures.append(f'{seed}: balanced accuracy drops beyond 0.5 percentage point')
        trigger = {}
        for cohort in ('wesad', 'field', 'legacy'):
            positive = np.array([r['cohort'] == cohort for r in rows]) & (y == 1)
            trigger[cohort] = {'positive_windows': int(positive.sum())}
            for threshold in cfg['application_thresholds']:
                before = float(np.mean(baseline[positive] >= threshold)) if positive.any() else None
                after = float(np.mean(candidate[positive] >= threshold)) if positive.any() else None
                trigger[cohort][str(threshold)] = {'baseline_recall': before, 'recent50_recall': after}
                if positive.sum() >= cfg['minimum_trigger_support'] and after < before - cfg['maximum_stress_trigger_recall_drop']:
                    failures.append(f'{seed}/{cohort}: stress trigger recall at {threshold} drops beyond 2 percentage points')
        device_negative = np.array([r['source'] == 'DEVICE' for r in rows]) & (y == 0)
        before_sat = int((device_negative & (baseline >= cfg['saturation_threshold'])).sum())
        after_sat = int((device_negative & (candidate >= cfg['saturation_threshold'])).sum())
        reduction = (before_sat - after_sat) / before_sat if before_sat else None
        if reduction is not None and reduction < cfg['minimum_device_negative_saturation_reduction']:
            failures.append(f'{seed}: device no-stress saturation reduction below 20%')
        onsets = {str(t): onset_comparison(rows, y, baseline, candidate, t) for t in cfg['application_thresholds']}
        for threshold, stats in onsets.items():
            if stats['retention'] is not None and stats['retention'] < cfg['minimum_first_stress_onset_retention']:
                failures.append(f'{seed}: first stress onset at {threshold} not retained within 10s in at least 98% of segments')
        repeats.append({'seed': seed, 'baseline': bm, 'recent50': cm, 'trigger_recall': trigger,
            'onsets': onsets, 'device_negative_saturation': {'baseline': before_sat, 'recent50': after_sat, 'reduction': reduction}})
    if json.loads((RUN / 'plan.json').read_bytes())['protected'] != recovery.protected():
        raise ValueError('Production files/data changed')
    report = {'format': cfg['format'], 'repeats': repeats, 'failures': failures,
        'decision': 'DO_NOT_PROMOTE' if failures else 'ELIGIBLE_FOR_PARITY_AND_HARDWARE_REPLAY',
        'production_changed': False, 'protected_hashes_unchanged': True,
        'limitations': ['Historically exposed data; not an independent test.',
            'Window labels do not locate physiological recovery onset.',
            'Lower saturation alone does not prove correct recovery.',
            'A software pass still requires native parity, lifecycle/control integration and device replay before promotion.']}
    paired.write(RUN / 'results.json', report)
    return report
