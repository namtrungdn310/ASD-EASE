"""Causal within-window trends; all 32 original features remain unchanged."""
from __future__ import annotations

import numpy as np

from src.feature_extraction import shared_projection as base

VERSION = 'shared-stress-recent50-v1'
EXTRA_FEATURES = tuple(f'recent{seconds}_{name}' for seconds in (10, 20) for name in (
    'hr_mean_delta', 'hr_slope', 'hr_observed_ratio',
    'gsr_mean_delta', 'gsr_slope', 'gsr_observed_ratio',
    'acc_norm_std_delta', 'acc_norm_mean_delta', 'acc_observed_ratio'))
FEATURES = base.FEATURES + EXTRA_FEATURES


def mean(values):
    valid = values[np.isfinite(values)]
    return float(np.mean(valid)) if len(valid) else np.nan


def std(values):
    valid = values[np.isfinite(values)]
    return float(np.std(valid)) if len(valid) else np.nan


def slope(values, times):
    valid = np.isfinite(values)
    if valid.sum() < 2:
        return np.nan
    x, t = values[valid], times[valid]
    x, t = x - x.mean(), t - t.mean()
    denominator = np.dot(t, t)
    return float(np.dot(t, x) / denominator) if denominator > 0 else np.nan


def extract(rows, start, end):
    original = base.extract(rows, start, end)  # Also checks order and window boundaries.
    times = np.array([r['end_ms'] for r in rows], dtype=float)
    channel = lambda name: np.array([np.nan if r.get(name) is None else r[name] for r in rows], dtype=float)
    hr, gsr = channel('hr'), channel('gsr_change')
    norm = np.linalg.norm(np.column_stack([channel(k) for k in ('ax', 'ay', 'az')]), axis=1)
    extra = []
    for seconds in (10, 20):
        recent = times > end - seconds * 1000
        previous = ~recent
        # Ratios use actual temporal support, not a count of fabricated samples.
        extra.extend([
            mean(hr[recent]) - mean(hr[previous]), slope(hr[recent], times[recent] / 1000),
            float(np.isfinite(hr[recent]).sum()) / seconds,
            mean(gsr[recent]) - mean(gsr[previous]), slope(gsr[recent], times[recent] / 1000),
            float(np.isfinite(gsr[recent]).sum()) / seconds,
            std(norm[recent]) - std(norm[previous]), mean(norm[recent]) - mean(norm[previous]),
            float(np.isfinite(norm[recent]).sum()) / seconds,
        ])
    result = dict(original)
    result.update(zip(EXTRA_FEATURES, (float(v) if np.isfinite(v) else None for v in extra), strict=True))
    return result
