"""Train-fold-only ACC splines + LR; isolated from production inference."""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
import importlib.metadata
import json
from pathlib import Path

import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import SplineTransformer, StandardScaler
from threadpoolctl import threadpool_limits

from src.models import family_selection_v2 as paired, final_refit
from src.models import recovery_window_study as recovery, shared_stress_study as study
from src.models.stable_threshold import select_threshold

ROOT = study.ROOT
CONTRACT = ROOT / 'contracts/acc_spline_study_v1.json'
RUN = ROOT / 'models/shared-stress-study-acc-spline-v1'


def config():
    return json.loads(CONTRACT.read_bytes())


def begin():
    X, y, rows = final_refit.load_all()
    groups = study.group_ids(rows)
    cfg = config()
    if X.shape[1] != cfg['input_features'] or list(study.FEATURES[14:23]) != [
        'acc_norm_mean', 'acc_norm_std', 'acc_norm_min', 'acc_norm_max',
        'acc_norm_ptp', 'acc_norm_energy', 'acc_x_std', 'acc_y_std', 'acc_z_std']:
        raise ValueError('Feature order differs from declared ACC block')
    plan = {'format': cfg['format'], 'config': cfg, 'rows': len(y),
        'groups': len(set(groups)), 'protected': recovery.protected(),
        'dependencies': {str(Path(p).relative_to(ROOT)): recovery.digest(p) for p in (
            CONTRACT, __file__, paired.__file__, final_refit.__file__, study.__file__,
            recovery.__file__, ROOT / 'src/models/stable_threshold.py')},
        'parent_plan_sha256': recovery.digest(paired.RUN / 'plan.json'),
        'X_sha256': paired.sha(np.asarray(X, dtype='<f8').tobytes()),
        'y_sha256': paired.sha(np.asarray(y, dtype='<i8').tobytes()),
        'rows_sha256': paired.sha(paired.packed(rows)),
        'packages': {p: importlib.metadata.version(p) for p in ('numpy', 'scipy', 'scikit-learn')},
        'independent_test_claim': False, 'production_changed': False}
    parent = json.loads((paired.RUN / 'plan.json').read_bytes())
    for key in ('X_sha256', 'y_sha256', 'rows_sha256'):
        if plan[key] != parent[key]:
            raise ValueError('Input order/data differ from the frozen baseline: ' + key)
    path = RUN / 'plan.json'
    if path.exists() and json.loads(path.read_bytes()) != plan:
        raise ValueError('Frozen study changed; preserve it and use a new version')
    paired.write(path, plan)
    return X, y, rows, groups


def estimator(spec, seed):
    cfg = config()
    # Impute before splitting columns so missing flags survive as ordinary
    # linear inputs in remainder. No raw ACC column also bypasses the spline.
    return Pipeline([
        ('imputer', SimpleImputer(strategy='median', add_indicator=True, keep_empty_features=True)),
        ('basis', ColumnTransformer([
            ('acc', SplineTransformer(n_knots=spec['knots'], degree=cfg['spline_degree'],
                knots=cfg['knot_strategy'], extrapolation=cfg['extrapolation'],
                include_bias=False), cfg['acc_indices'])], remainder='passthrough')),
        ('scaler', StandardScaler()),
        ('model', LogisticRegression(C=spec['C'], max_iter=3000, random_state=seed))])


def fit(spec, X, y, rows, seed):
    pipe = estimator(spec, seed)
    with threadpool_limits(limits=paired.protocol()['threads']):
        pipe.fit(X, y, model__sample_weight=study.training_weights(y, rows))
    return pipe


def onset_comparison(rows, y, baseline, candidate, threshold):
    """Crossings in contiguous label segments, never across timeline gaps."""
    sequences = defaultdict(list)
    for i, row in enumerate(rows):
        sequences[recovery.segment_key(row)].append(i)
    events, retained, delays = 0, 0, []
    for ids in sequences.values():
        chunks, part, last = [], [], None
        for i in sorted(ids, key=lambda j: rows[j]['window_end_ms']):
            end = rows[i]['window_end_ms']
            if last is not None and end - last != config()['step_ms']:
                chunks.append(part)
                part = []
            part.append(i)
            last = end
        if part:
            chunks.append(part)
        for part in chunks:
            b = next((rows[i]['window_end_ms'] for i in part if y[i] == 1 and baseline[i] >= threshold), None)
            if b is None:
                continue
            events += 1
            c = next((rows[i]['window_end_ms'] for i in part if y[i] == 1 and candidate[i] >= threshold), None)
            if c is not None:
                delays.append((c - b) / 1000)
                retained += int(c - b <= config()['maximum_first_stress_onset_delay_ms'])
    return {'baseline_segments_with_onset': events, 'retained_within_10s': retained,
        'retention': retained / events if events else None,
        'matched_delay_seconds_median': float(np.median(delays)) if delays else None}


def assess(y, rows, baseline, candidate, bt, ct):
    cfg = config()
    bm = paired.metrics(y, baseline, rows, bt)
    cm = paired.metrics(y, candidate, rows, ct)
    failures = []
    if cm['cohort_equal_participant_balanced_accuracy'] < bm['cohort_equal_participant_balanced_accuracy'] - cfg['maximum_balanced_accuracy_drop']:
        failures.append('balanced_accuracy')
    triggers = {}
    reliability = {}
    for cohort in sorted({r['cohort'] for r in rows}):
        mask = np.array([r['cohort'] == cohort for r in rows])
        positive = mask & (y == 1)
        triggers[cohort] = {'positive_windows': int(positive.sum())}
        for t in cfg['application_thresholds']:
            before = float(np.mean(baseline[positive] >= t)) if positive.any() else None
            after = float(np.mean(candidate[positive] >= t)) if positive.any() else None
            triggers[cohort][str(t)] = {'baseline': before, 'spline': after}
            if positive.sum() >= cfg['minimum_trigger_support'] and after < before - cfg['maximum_stress_trigger_recall_drop']:
                failures.append(f'{cohort}/trigger_{t}')
        reliability[cohort] = {}
        for name, p in (('baseline', baseline), ('spline', candidate)):
            high = mask & (p >= cfg['saturation_threshold'])
            reliability[cohort][name] = {'windows_at_least_99': int(high.sum()),
                'mean_probability': float(p[high].mean()) if high.any() else None,
                'positive_label_fraction': float(y[high].mean()) if high.any() else None}
    onsets = {str(t): onset_comparison(rows, y, baseline, candidate, t) for t in cfg['application_thresholds']}
    for t, stats in onsets.items():
        if stats['retention'] is not None and stats['retention'] < cfg['minimum_first_stress_onset_retention']:
            failures.append(f'onset_{t}')
    device = np.array([r['source'] == 'DEVICE' for r in rows])
    negative = device & (y == 0)
    bs = int((negative & (baseline >= cfg['saturation_threshold'])).sum())
    cs = int((negative & (candidate >= cfg['saturation_threshold'])).sum())
    brier = {name: float(np.mean((p[device] - y[device]) ** 2)) if device.any() else None
             for name, p in (('baseline', baseline), ('spline', candidate))}
    return {'baseline': bm, 'spline': cm, 'quality_failures': failures,
        'trigger_recall': triggers, 'onsets': onsets, 'high_probability_reliability': reliability,
        'device_brier': brier, 'device_negative_saturation': {'baseline': bs, 'spline': cs,
            'reduction': (bs - cs) / bs if bs else None}}


def choose(candidates):
    """Training-only choice. Failure remains explicit if no candidate qualifies."""
    eligible = [c for c in candidates if not c['assessment']['quality_failures']]
    if eligible:
        def rank(c):
            a = c['assessment']
            return (-a['device_negative_saturation']['spline'],
                -(a['device_brier']['spline'] if a['device_brier']['spline'] is not None else float('inf')),
                a['spline']['cohort_equal_participant_balanced_accuracy'])
        return max(eligible, key=rank), True
    def quality(c):
        r = c['rank']
        return (Fraction(r['cohort_person_ba_exact']), Fraction(r['stress_f2_exact']),
            Fraction(r['macro_f1_exact']), -c['assessment']['spline']['overall']['brier'])
    return max(candidates, key=quality), False


def tune(X, y, rows, groups, seed, baseline_spec):
    folds = paired.group_folds(X, y, rows, groups, config()['inner_folds'], seed)
    reference = np.full(len(y), np.nan)
    for train, held in folds:
        pipe = paired.fit(baseline_spec, X[train], y[train], [rows[i] for i in train], seed)
        reference[held] = paired.predict(pipe, X[held])
    bt, _ = select_threshold(y, reference, rows, paired.protocol()['thresholds'])
    candidates = []
    for knots in config()['spline_knots']:
        for c in config()['lr_c']:
            spec = {'name': f'acc_spline_k{knots}_c{c}', 'knots': knots, 'C': c}
            p = np.full(len(y), np.nan)
            for train, held in folds:
                pipe = fit(spec, X[train], y[train], [rows[i] for i in train], seed)
                p[held] = paired.predict(pipe, X[held])
            if not np.isfinite(p).all():
                raise ValueError('Incomplete inner predictions')
            ct, rank = select_threshold(y, p, rows, paired.protocol()['thresholds'])
            candidates.append({'spec': spec, 'threshold': ct, 'rank': rank,
                'assessment': assess(y, rows, reference, p, bt, ct)})
    chosen, eligible = choose(candidates)
    return chosen, candidates, eligible


def outer(seed, fold):
    X, y, rows, groups = begin()
    path = RUN / 'outer' / f'{seed}-{fold}.json'
    if path.exists():
        saved = json.loads(path.read_bytes())
        if recovery.digest(path.with_suffix('.npz')) != saved['predictions_sha256']:
            raise ValueError('Changed spline checkpoint')
        return saved
    parent = paired.RUN / 'outer' / f'{seed}-{fold}.json'
    meta = json.loads(parent.read_bytes())
    if recovery.digest(parent.with_suffix('.npz')) != meta['predictions_sha256']:
        raise ValueError('Changed baseline checkpoint')
    original = np.load(parent.with_suffix('.npz'), allow_pickle=False)
    held = original['held']
    train = np.setdiff1d(np.arange(len(y)), held)
    audit = paired.audit_split(rows, groups, train, held)
    if audit != meta['split_audit']:
        raise ValueError('Baseline split differs')
    chosen, candidates, eligible = tune(X[train], y[train], [rows[i] for i in train],
        groups[train], seed + 101, meta['families']['logistic']['chosen_spec'])
    pipe = fit(chosen['spec'], X[train], y[train], [rows[i] for i in train], seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path.with_suffix('.npz'), held=held, baseline=original['logistic'],
        spline=paired.predict(pipe, X[held]))
    report = {'seed': seed, 'fold': fold, 'split_audit': audit, 'chosen': chosen,
        'inner_eligible': eligible, 'candidates': candidates,
        'baseline_threshold': meta['families']['logistic']['threshold'],
        'internal_inputs': int(pipe.named_steps['model'].coef_.shape[1]),
        'predictions_sha256': recovery.digest(path.with_suffix('.npz'))}
    paired.write(path, report)
    print(f'Seed {seed}, fold {fold + 1}/5: {chosen["spec"]["name"]}; inner eligible={eligible}', flush=True)
    return report


def evaluate():
    _, y, rows, _ = begin()
    repeats, failures = [], []
    for seed in config()['repeat_seeds']:
        baseline, spline, bt, ct = (np.full(len(y), np.nan) for _ in range(4))
        seen = np.zeros(len(y), dtype=int)
        for fold in range(config()['outer_folds']):
            path = RUN / 'outer' / f'{seed}-{fold}.json'
            meta = json.loads(path.read_bytes())
            if recovery.digest(path.with_suffix('.npz')) != meta['predictions_sha256']:
                raise ValueError('Changed predictions')
            data = np.load(path.with_suffix('.npz'), allow_pickle=False)
            held = data['held']
            seen[held] += 1
            baseline[held], spline[held] = data['baseline'], data['spline']
            bt[held], ct[held] = meta['baseline_threshold'], meta['chosen']['threshold']
        if not np.all(seen == 1) or not all(np.isfinite(p).all() for p in (baseline, spline, bt, ct)):
            raise ValueError('Incomplete or overlapping OOF predictions')
        result = assess(y, rows, baseline, spline, bt, ct)
        errors = list(result['quality_failures'])
        reduction = result['device_negative_saturation']['reduction']
        if reduction is not None and reduction < config()['minimum_device_negative_saturation_reduction']:
            errors.append('device_negative_saturation_reduction')
        brier = result['device_brier']
        if brier['baseline'] is not None and brier['spline'] > brier['baseline'] + config()['maximum_device_brier_increase']:
            errors.append('device_brier')
        failures.extend(f'{seed}/{err}' for err in errors)
        repeats.append({'seed': seed, **result, 'promotion_failures': errors})
    if json.loads((RUN / 'plan.json').read_bytes())['protected'] != recovery.protected():
        raise ValueError('Production files or source observations changed')
    result = {'format': config()['format'], 'repeats': repeats, 'failures': failures,
        'decision': 'DO_NOT_PROMOTE' if failures else 'ELIGIBLE_FOR_NATIVE_PARITY',
        'production_changed': False, 'protected_hashes_unchanged': True,
        'limitations': ['Retrospective, historically exposed data; overlapping windows are not independent.',
            'Binary labels do not locate physiological recovery or validate severity thresholds.',
            'No recovery speed claim; no asymmetric recovery controller is deployed.',
            'Outer OOF models differ from the all-data production model.',
            'A software pass still needs native parity, resource measurements and integration review.']}
    paired.write(RUN / 'results.json', result)
    return result
