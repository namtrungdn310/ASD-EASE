"""Paired repeated nested GroupCV. Does not overwrite any earlier study/model."""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from sklearn.model_selection import StratifiedGroupKFold
from threadpoolctl import threadpool_limits

from src.feature_extraction.grouped_split import ownership_keys
from src.models import final_refit, shared_stress_study as study
from src.models.stable_threshold import select_threshold

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / 'contracts/shared_model_selection_v2.json'
RUN = ROOT / 'models/shared-model-selection-v2'
FAMILIES = ('logistic', 'extra')


def packed(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def write(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.pending')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    temporary.replace(path)


def protocol():
    return json.loads(CONTRACT.read_text(encoding='utf-8'))


def begin(run=RUN):
    X, y, rows = final_refit.load_all()
    groups = study.group_ids(rows)
    source = sha(Path(__file__).read_bytes())
    plan = {'format': 'paired-family-study-v2', 'protocol': protocol(),
            'recipe_sha256': source, 'rows': len(y), 'groups': len(set(groups)),
            'feature_names': list(study.FEATURES),
            'X_sha256': sha(np.asarray(X, dtype='<f8').tobytes()),
            'y_sha256': sha(np.asarray(y, dtype='<i8').tobytes()),
            'rows_sha256': sha(packed(rows)),
            'dependencies_sha256': {p.name: sha(p.read_bytes()) for p in
                (Path(study.__file__), Path(final_refit.__file__), ROOT/'src/models/stable_threshold.py',
                 ROOT/'src/feature_extraction/grouped_split.py')},
            'independent_test_claim': False, 'production_changed': False}
    path = Path(run)/'plan.json'
    if path.exists() and json.loads(path.read_text()) != plan:
        raise ValueError('Frozen comparison differs; preserve it and use a new run/version')
    write(path, plan)
    return X, y, rows, groups


def audit_split(rows, groups, train, held):
    if set(train) & set(held) or set(groups[train]) & set(groups[held]):
        raise ValueError('Group/row leakage')
    left = {key for i in train for key in ownership_keys(rows[i])}
    right = {key for i in held for key in ownership_keys(rows[i])}
    if left & right:
        raise ValueError('Subject/session/segment leakage')
    timelines = defaultdict(list)
    for role, ids in enumerate((train, held)):
        for i in ids:
            r = rows[i]
            timelines[(r['source'], r['recording_id'])].append((r['window_start_ms'], r['window_end_ms'], role))
    for intervals in timelines.values():
        latest = {}
        for start, end, role in sorted(intervals):
            if any(other != role and stop > start for other, stop in latest.items()):
                raise ValueError('Raw timeline overlap across training and held data')
            latest[role] = max(end, latest.get(role, end))
    return {'group_overlap': 0, 'ownership_overlap': 0, 'raw_time_overlap': 0,
            'train_indices_sha256': sha(packed(list(map(int, train)))),
            'held_indices_sha256': sha(packed(list(map(int, held))))}


def group_folds(X, y, rows, groups, count, seed):
    result = list(StratifiedGroupKFold(count, shuffle=True, random_state=seed).split(X, y, groups))
    seen = np.zeros(len(y), dtype=int)
    for train, held in result:
        audit_split(rows, groups, train, held)
        if set(map(int, y[train])) != {0, 1}:
            raise ValueError('Training fold lacks a class')
        seen[held] += 1
    if not np.all(seen == 1): raise ValueError('Each row must be held exactly once')
    return result


def fit(spec, X, y, rows, seed):
    pipe = study.estimator(spec)
    pipe.set_params(model__random_state=seed)
    if spec['family'] == 'extra': pipe.set_params(model__n_jobs=protocol()['threads'])
    with threadpool_limits(limits=protocol()['threads']):
        pipe.fit(X, y, model__sample_weight=study.training_weights(y, rows))
    return pipe


def predict(pipe, X):
    with threadpool_limits(limits=protocol()['threads']):
        p = np.asarray(pipe.predict_proba(X)[:, 1], dtype=float)
    if p.shape != (len(X),) or not np.isfinite(p).all() or np.any((p < 0) | (p > 1)):
        raise ValueError('Invalid model probabilities')
    return p


def metrics(y, probability, rows, threshold):
    p = np.asarray(probability); t = np.broadcast_to(threshold, p.shape)
    by_subject, by_cohort = {}, {}
    for person in sorted({r['subject_group'] for r in rows}):
        ids = np.array([i for i, r in enumerate(rows) if r['subject_group'] == person])
        by_subject[person] = {**study.metrics(y[ids], p[ids], t[ids]), 'cohort': rows[ids[0]]['cohort']}
    for cohort in sorted({r['cohort'] for r in rows}):
        ids = np.array([i for i, r in enumerate(rows) if r['cohort'] == cohort])
        people = [v for v in by_subject.values() if v['cohort'] == cohort]
        by_cohort[cohort] = {**study.metrics(y[ids], p[ids], t[ids]), 'participants': len(people),
            'participant_balanced_accuracy': float(np.mean([v['balanced_accuracy'] for v in people]))}
    return {'overall': study.metrics(y, p, t), 'by_cohort': by_cohort, 'by_subject': by_subject,
            'cohort_equal_participant_balanced_accuracy': float(np.mean([v['participant_balanced_accuracy'] for v in by_cohort.values()]))}


def tune(family, X, y, rows, groups, seed, fold_count=None):
    config = protocol()
    folds = group_folds(X, y, rows, groups, fold_count or config['inner_folds'], seed)
    candidates = []
    for spec in config['families'][family]:
        oof = np.zeros(len(y))
        for train, held in folds:
            pipe = fit(spec, X[train], y[train], [rows[i] for i in train], seed)
            oof[held] = predict(pipe, X[held])
        threshold, exact = select_threshold(y, oof, rows, config['thresholds'])
        report = metrics(y, oof, rows, threshold)
        candidates.append({'spec': spec, 'threshold': threshold, 'exact_rank': exact, 'metrics': report})
    # Exact fractions avoid float roundoff changing a tied model/threshold.
    def rank(c):
        r = c['exact_rank']; m = c['metrics']['overall']
        return (Fraction(r['cohort_person_ba_exact']), Fraction(r['stress_f2_exact']),
                Fraction(r['macro_f1_exact']), -m['brier'])
    chosen = max(candidates, key=rank)
    return chosen, candidates


def evaluate_outer(seed, fold_index, run=RUN):
    run = Path(run); X, y, rows, groups = begin(run)
    folds = group_folds(X, y, rows, groups, protocol()['outer_folds'], seed)
    train, held = folds[fold_index]
    path = run/f'outer/{seed}-{fold_index}.json'
    npz = path.with_suffix('.npz')
    if path.exists():
        result = json.loads(path.read_text())
        if not npz.is_file() or sha(npz.read_bytes()) != result['predictions_sha256']:
            raise ValueError('Outer prediction checkpoint differs')
        return result
    result = {'seed': seed, 'fold': fold_index, 'train_rows': len(train), 'held_rows': len(held),
              'split_audit': audit_split(rows, groups, train, held), 'families': {}}
    predictions = {'held': held}
    for family in FAMILIES:
        subset = [rows[i] for i in train]
        chosen, candidates = tune(family, X[train], y[train], subset, groups[train], seed + 101)
        pipe = fit(chosen['spec'], X[train], y[train], subset, seed)
        p = predict(pipe, X[held]); predictions[family] = p
        result['families'][family] = {'chosen_spec': chosen['spec'], 'threshold': chosen['threshold'],
            'inner_candidates': candidates, 'held_metrics': metrics(y[held], p, [rows[i] for i in held], chosen['threshold'])}
        print(f'Outer seed={seed} fold={fold_index} {family}: complete', flush=True)
    npz.parent.mkdir(parents=True, exist_ok=True); np.savez_compressed(npz, **predictions)
    result['predictions_sha256'] = sha(npz.read_bytes()); write(path, result)
    return result


def policy_tier(previous, p):
    ppm = int(np.floor(float(p)*1_000_000 + .5))
    if previous == 'HIGH': return 'NONE' if ppm <= 650000 else 'MODERATE' if ppm <= 850000 else 'HIGH'
    if previous == 'MODERATE': return 'NONE' if ppm <= 650000 else 'HIGH' if ppm >= 900000 else 'MODERATE'
    return 'HIGH' if ppm >= 900000 else 'MODERATE' if ppm >= 800000 else 'NONE'


def policy_replay(y, probability, rows):
    sequences = defaultdict(list); attention = np.zeros(len(y)); high_pairs = 0
    for i, r in enumerate(rows):
        sequences[(r['source'], r['subject_group'], r['recording_id'], r['segment_id'])].append(i)
    for ids in sequences.values():
        tier, previous_end, high_start, fired = 'NONE', None, None, False
        for i in sorted(ids, key=lambda j: rows[j]['window_end_ms']):
            end = rows[i]['window_end_ms']
            if previous_end is None or end-previous_end != 10000:
                tier, high_start, fired = 'NONE', None, False
            tier = policy_tier(tier, probability[i]); attention[i] = float(tier != 'NONE')
            if tier != 'HIGH': high_start, fired = None, False
            elif high_start is None: high_start = end
            elif end-high_start >= 10000 and not fired:
                high_pairs += 1; fired = True
            previous_end = end
    report = metrics(y, probability, rows, np.where(attention == 1, -1., 2.))
    return {'binary_attention_metrics': report, 'potential_high_pairs': high_pairs,
            'scope': 'offline policy replay only; no 1Hz contact/freshness proof or true severity labels'}


def paired_bootstrap(repeats, rows, groups, count):
    people = sorted({r['subject_group'] for r in rows})
    owners = {r['subject_group']: (groups[i], r['cohort']) for i, r in enumerate(rows)}
    by_cohort = defaultdict(set)
    for group, cohort in owners.values(): by_cohort[cohort].add(group)
    per_person = {f: {p: float(np.mean([r[f]['metrics']['by_subject'][p]['balanced_accuracy'] for r in repeats]))
                        for p in people} for f in FAMILIES}
    rng = np.random.default_rng(protocol()['final_seed']); deltas = []
    for _ in range(count):
        values = {f: [] for f in FAMILIES}
        for cohort in sorted(by_cohort):
            available = sorted(by_cohort[cohort]); selected = rng.choice(available, len(available), replace=True)
            members = [p for group in selected for p in people if owners[p] == (group, cohort)]
            for f in FAMILIES: values[f].append(float(np.mean([per_person[f][p] for p in members])))
        deltas.append(float(np.mean(values['logistic'])-np.mean(values['extra'])))
    return {'method': 'paired component bootstrap within cohort; repeat-averaged person scores',
            'iterations': count, 'delta_logistic_minus_extra_ci95': list(map(float, np.percentile(deltas, [2.5,97.5]))),
            'independent_groups_by_cohort': {c: len(v) for c, v in by_cohort.items()},
            'independent_test_claim': False}


def choose_family(scores, margin):
    delta = scores['logistic'] - scores['extra']
    if abs(delta) <= margin:
        return 'logistic', 'QUALITY_WITHIN_1PP_PREFER_LOWER_NATIVE_COST'
    return ('logistic' if delta > 0 else 'extra'), 'HIGHER_PAIRED_GROUP_BALANCED_ACCURACY'


def summarize(run=RUN):
    run = Path(run); X, y, rows, groups = begin(run); repeats = []
    for seed in protocol()['repeat_seeds']:
        data = {f: np.full(len(y), np.nan) for f in FAMILIES}
        thresholds = {f: np.full(len(y), np.nan) for f in FAMILIES}; seen = np.zeros(len(y), int)
        for fold in range(protocol()['outer_folds']):
            record = json.loads((run/f'outer/{seed}-{fold}.json').read_text())
            path = run/f'outer/{seed}-{fold}.npz'
            if sha(path.read_bytes()) != record['predictions_sha256']: raise ValueError('Outer checkpoint changed')
            with np.load(path, allow_pickle=False) as predictions:
                ids = predictions['held']; seen[ids] += 1
                for f in FAMILIES:
                    data[f][ids] = predictions[f]; thresholds[f][ids] = record['families'][f]['threshold']
        if not np.all(seen == 1): raise ValueError('Repeated OOF coverage differs')
        item = {'seed': seed}
        for f in FAMILIES:
            item[f] = {'metrics': metrics(y, data[f], rows, thresholds[f]),
                       'policy_replay': policy_replay(y, data[f], rows)}
        repeats.append(item)
    scores = {f: float(np.mean([r[f]['metrics']['cohort_equal_participant_balanced_accuracy'] for r in repeats])) for f in FAMILIES}
    winner, reason = choose_family(scores, protocol()['equivalence_margin'])
    report = {'format': 'paired-family-comparison-v2', 'rows': len(y), 'components': len(set(groups)),
        'plan_sha256': sha((run/'plan.json').read_bytes()), 'repeats': repeats, 'primary_scores': scores,
        'selected_family': winner, 'selection_reason': reason,
        'paired_bootstrap': paired_bootstrap(repeats, rows, groups, protocol()['bootstrap_iterations']),
        'independent_test_claim': False, 'fit_on_all_accuracy_reported': False}
    write(run/'comparison.json', report)
    lock = {'selected_family': winner, 'reason': reason, 'comparison_sha256': sha((run/'comparison.json').read_bytes()),
            'plan_sha256': report['plan_sha256'], 'protocol_sha256': sha(CONTRACT.read_bytes())}
    path = run/'selection.lock.json'
    if path.exists() and json.loads(path.read_text()) != lock: raise ValueError('Refuse to replace selected family')
    write(path, lock); return report


def final_choice(run=RUN):
    run = Path(run); X, y, rows, groups = begin(run)
    lock = json.loads((run/'selection.lock.json').read_text())
    if sha((run/'comparison.json').read_bytes()) != lock['comparison_sha256']: raise ValueError('Selection evidence changed')
    chosen, candidates = tune(lock['selected_family'], X, y, rows, groups,
                              protocol()['final_seed'], protocol()['outer_folds'])
    result = {'family_selection_sha256': sha((run/'selection.lock.json').read_bytes()),
              'chosen': chosen, 'candidates': candidates, 'selection_from_development_oof_not_final_accuracy': True}
    path = run/'final-choice.json'
    if path.exists() and json.loads(path.read_text()) != result: raise ValueError('Final choice differs')
    write(path, result); return result
