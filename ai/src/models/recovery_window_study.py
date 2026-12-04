"""Offline short-window recovery experiment; never writes a production model."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np

from src.feature_extraction import shared_projection as projection
from src.models import family_selection_v2 as paired, final_refit, shared_stress_study as study

ROOT = study.ROOT
SOURCE = ROOT / 'data/processed/shared-stress/shared-stress-1hz-v1'
CONTRACT = ROOT / 'contracts/recovery_window_20s_v1.json'
RUN = ROOT / 'models/shared-stress-study-recovery20-v1'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def config():
    return json.loads(CONTRACT.read_bytes())


def protected():
    paths = [ROOT / 'edge_firmware/include' / name for name in (
        'model_generated_shared_v2.h', 'model_generated_shared_active.json',
        'shared_model_active.h', 'processing/shared_features.h', 'processing/shared_edge_ai.h',
        'processing/alert_policy.h')]
    paths += [SOURCE / name for name in ('manifest.json', 'observations.jsonl', 'segments.jsonl')]
    paths += [paired.RUN / 'final' / name for name in ('model.joblib', 'refit.lock.json')]
    return {str(path.relative_to(ROOT)): digest(path) for path in paths}


def segment_key(row):
    return tuple(str(row[name]) for name in ('source', 'subject_id', 'recording_id', 'segment_id'))


def tail_features(observations, start, end):
    """Use the original causal GSR baseline and preserve missing seconds."""
    if end - start < 20000:
        return None
    left = end - 20000
    selected = [row for row in observations if left < row['end_ms'] <= end]
    if len(selected) != 20 or [r['end_ms'] for r in selected] != list(range(left + 1000, end + 1, 1000)):
        return None
    result = projection.extract(selected, left, end)
    return [np.nan if result[name] is None else result[name] for name in projection.FEATURES]


def begin():
    X, y, rows = final_refit.load_all()
    groups = study.group_ids(rows)
    manifest = json.loads((SOURCE / 'manifest.json').read_bytes())
    for name in ('observations.jsonl', 'segments.jsonl'):
        if digest(SOURCE / name) != manifest['outputs_sha256'][name]:
            raise ValueError('Changed observation source: ' + name)
    plan = {'format': config()['format'], 'config': config(), 'rows': len(rows),
        'protected': protected(), 'recipe_sha256': digest(__file__),
        'feature_order': list(projection.FEATURES), 'config_sha256': digest(CONTRACT),
        'parent_plan_sha256': digest(paired.RUN / 'plan.json'),
        'X_sha256': paired.sha(np.asarray(X, dtype='<f8').tobytes()),
        'y_sha256': paired.sha(np.asarray(y, dtype='<i8').tobytes()),
        'rows_sha256': paired.sha(paired.packed(rows)),
        'independent_test_claim': False, 'production_changed': False}
    path = RUN / 'plan.json'
    if path.exists() and json.loads(path.read_bytes()) != plan:
        raise ValueError('Existing run differs; preserve its evidence and use a new version')
    paired.write(path, plan)
    return X, y, rows, groups


def prepare():
    X, y, rows, groups = begin()
    by_segment = defaultdict(list)
    by_recording = defaultdict(list)
    segments = {segment_key(r): r for r in (
        json.loads(line) for line in (SOURCE / 'segments.jsonl').read_text(encoding='utf-8').splitlines())}
    with (SOURCE / 'observations.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            if 'segment_id' in row:
                by_segment[segment_key(row)].append(row)
            else:
                by_recording[tuple(str(row[k]) for k in ('source', 'subject_id', 'recording_id'))].append(row)
    for observations in list(by_segment.values()) + list(by_recording.values()):
        if any(a['end_ms'] >= b['end_ms'] for a, b in zip(observations, observations[1:])):
            raise ValueError('Non-monotonic observation stream')
    aux = np.full_like(X, np.nan)
    eligible = np.zeros(len(rows), dtype=bool)
    for i, row in enumerate(rows):
        key = segment_key(row)
        segment = segments[key]
        if row['window_start_ms'] < segment['start_ms'] or row['window_end_ms'] > segment['end_ms']:
            raise ValueError('Parent window crosses its annotated segment')
        # WESAD observations cover the whole recording; labels live in segments.
        # Select by the already bounded parent window without resetting its causal baseline.
        observations = by_segment[key] if key in by_segment else by_recording[key[:3]]
        values = tail_features(observations, row['window_start_ms'], row['window_end_ms'])
        if values is not None:
            aux[i] = values
            eligible[i] = True
    np.savez_compressed(RUN / 'features.npz', X20=aux, eligible=eligible)
    report = {'rows': len(rows), 'eligible_20s': int(eligible.sum()),
        'excluded_short_or_incomplete': int((~eligible).sum()),
        'feature_cache_sha256': digest(RUN / 'features.npz'),
        'future_observations_used': 0, 'cross_segment_windows': 0,
        'gsr_baseline': 'Original causal baseline; not recomputed in the short window',
        'hr_observed_bins': 'Count in 20 seconds; a separately fitted model learns this scale',
        'label_policy': 'Inherit homogeneous annotated parent segment; never use model output as label'}
    paired.write(RUN / 'features.json', report)
    return report


def train():
    X, y, rows, groups = begin()
    feature_report = json.loads((RUN / 'features.json').read_bytes())
    if digest(RUN / 'features.npz') != feature_report['feature_cache_sha256']:
        raise ValueError('Feature cache differs')
    cache = np.load(RUN / 'features.npz')
    X20, eligible = cache['X20'], cache['eligible']
    for seed in config()['repeat_seeds']:
        p60, p20 = np.full(len(y), np.nan), np.full(len(y), np.nan)
        audits = []
        for fold in range(5):
            parent = paired.RUN / 'outer' / f'{seed}-{fold}.json'
            metadata = json.loads(parent.read_bytes())
            if digest(parent.with_suffix('.npz')) != metadata['predictions_sha256']:
                raise ValueError('Frozen 60s OOF predictions differ')
            original = np.load(parent.with_suffix('.npz'))
            held = original['held']
            fit = np.setdiff1d(np.arange(len(y)), held)
            audit = paired.audit_split(rows, groups, fit, held)
            for key in ('train_indices_sha256', 'held_indices_sha256'):
                if audit[key] != metadata['split_audit'][key]:
                    raise ValueError('Parent fold does not match the current dataset')
            audits.append(audit)
            fit20, held20 = fit[eligible[fit]], held[eligible[held]]
            model = paired.fit(config()['auxiliary_spec'], X20[fit20], y[fit20],
                [rows[i] for i in fit20], seed)
            p60[held] = original['logistic']
            p20[held20] = paired.predict(model, X20[held20])
            print(f'Seed {seed}, fold {fold + 1}/5: trained on {len(fit20)}, held {len(held20)}', flush=True)
        if not np.isfinite(p60).all() or not np.isfinite(p20[eligible]).all():
            raise ValueError('Incomplete OOF predictions')
        np.savez_compressed(RUN / f'oof-{seed}.npz', p60=p60, p20=p20)
        paired.write(RUN / f'oof-{seed}.json', {'seed': seed, 'split_audits': audits,
            'predictions_sha256': digest(RUN / f'oof-{seed}.npz'),
            'model': config()['auxiliary_spec'], 'threshold_fitted_on_held_data': False,
            'qualification': 'Same historical folds; auxiliary C fixed before this experiment. Retrospective, not independent.'})
    return {'repeats': len(config()['repeat_seeds']), 'folds_per_repeat': 5, 'production_changed': False}


def recovery_signals(rows, p60, p20):
    """A proposal only: two 20s-low results, 10s apart, while the main tier is high.

    Does not modify p60 or drive a state machine. That would require separate
    validation against rebound and contact/grace, which window labels cannot prove.
    """
    sequences = defaultdict(list)
    for i, row in enumerate(rows):
        sequences[segment_key(row)].append(i)
    high = np.zeros(len(rows), dtype=bool)
    signal = np.zeros(len(rows), dtype=bool)
    episode = np.full(len(rows), -1, dtype=int)
    episode_number = 0
    cfg = config()
    for ids in sequences.values():
        tier, streak, last_end, current_episode = 'NONE', 0, None, -1
        for i in sorted(ids, key=lambda j: rows[j]['window_end_ms']):
            end = rows[i]['window_end_ms']
            if last_end is None or end - last_end != cfg['step_ms']:
                tier, streak, current_episode = 'NONE', 0, -1
            previous = tier
            tier = paired.policy_tier(tier, p60[i])
            if tier == 'HIGH' and previous != 'HIGH':
                current_episode = episode_number
                episode_number += 1
                streak = 0
            if tier != 'HIGH':
                streak = 0
            else:
                high[i] = True
                episode[i] = current_episode
                streak = streak + 1 if np.isfinite(p20[i]) and p20[i] <= cfg['auxiliary_normal_max'] else 0
                signal[i] = streak >= cfg['consecutive_auxiliary_results']
            last_end = end
    return high, signal, episode


def evaluate():
    _, y, rows, _ = begin()
    reports = []
    for seed in config()['repeat_seeds']:
        path = RUN / f'oof-{seed}.npz'
        if digest(path) != json.loads(path.with_suffix('.json').read_bytes())['predictions_sha256']:
            raise ValueError('OOF predictions differ')
        pred = np.load(path)
        high, signal, episode = recovery_signals(rows, pred['p60'], pred['p20'])
        by_cohort = {}
        for cohort in ('wesad', 'field', 'legacy'):
            cohort_mask = np.array([r['cohort'] == cohort for r in rows])
            negative_high = cohort_mask & high & (y == 0)
            positive_high = cohort_mask & high & (y == 1)
            down_negative = int((negative_high & signal).sum())
            down_positive = int((positive_high & signal).sum())
            by_cohort[cohort] = {
                'no_stress_high_windows': int(negative_high.sum()),
                'potential_correct_downshifts': down_negative,
                'negative_high_reduction': down_negative / int(negative_high.sum()) if negative_high.any() else None,
                'stress_high_windows': int(positive_high.sum()),
                'potential_false_downshifts': down_positive,
                'stress_high_downshift_fraction': down_positive / int(positive_high.sum()) if positive_high.any() else None,
                'stress_high_episodes_touched': len(set(episode[positive_high & signal])),
            }
        reports.append({'seed': seed, 'by_cohort': by_cohort})
    failures = []
    for repeat in reports:
        for cohort, scores in repeat['by_cohort'].items():
            if (scores['no_stress_high_windows'] >= config()['minimum_negative_high_windows_for_reduction_guard']
                    and scores['negative_high_reduction'] < config()['minimum_negative_high_window_reduction']):
                failures.append(f"{repeat['seed']}/{cohort}: fewer than 20% negative-high windows improved")
            rate = scores['stress_high_downshift_fraction']
            if rate is not None and rate > config()['maximum_stress_high_window_downshift_fraction']:
                failures.append(f"{repeat['seed']}/{cohort}: false downshift {rate:.3%} exceeds 2%")
            if scores['stress_high_episodes_touched']:
                failures.append(f"{repeat['seed']}/{cohort}: recovery proposed inside labeled-stress high episodes")
    plan = json.loads((RUN / 'plan.json').read_bytes())
    if plan['protected'] != protected():
        raise ValueError('Protected production files/data changed during the experiment')
    report = {'format': config()['format'], 'repeats': reports,
        'false_downshift_guard_passed': not failures, 'failures': failures,
        'decision': 'DO_NOT_DEPLOY' if failures else 'SOFTWARE_SCREEN_ONLY_NOT_DEPLOYED',
        'production_changed': False, 'protected_hashes_unchanged': True,
        'limitations': ['Retrospective data, not an independent test.',
            'Binary homogeneous-segment labels do not locate the onset of physiological recovery.',
            'Overlapping 20s windows are not independent confirmations.',
            'No contact/grace/reset replay or full candidate state machine has been validated.',
            'The 60s upward path is unchanged because proposals are recorded separately, not applied.',
            'No short-window model was exported or flashed.']}
    paired.write(RUN / 'results.json', report)
    return report
