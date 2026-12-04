"""Offline HR continuation candidates. Never imported by the live model.

Input timestamps identify completed observation bins, NOT independent beats.
Only hr_mean changes; all measures of variability and observed coverage remain
from observed bins. Zero-order holding is causal and never backfills a gap.
"""
from __future__ import annotations

import math
import numpy as np

from . import shared_projection as reference

VARIANTS = ('observed', 'fixed025', 'decay025', 'decay_budget025')
HOLD_SECONDS = 12
DECAY_SUM = sum(1 - second / HOLD_SECONDS for second in range(1, HOLD_SECONDS + 1))


def weight(variant, age_seconds):
    if variant not in VARIANTS: raise ValueError('Unknown HR continuation variant')
    if variant == 'observed' or not 0 < age_seconds <= HOLD_SECONDS: return 0.
    if variant == 'fixed025': return .25
    value = .25 * max(0., 1 - age_seconds / HOLD_SECONDS)
    return value / DECAY_SUM if variant == 'decay_budget025' else value


def continue_rows(rows, variant):
    """One recording, sorted once. Caller must reset between recording owners."""
    if variant not in VARIANTS: raise ValueError('Unknown HR continuation variant')
    last_value, last_at, previous = None, None, None
    result = []
    for row in rows:
        end = row['end_ms']
        if previous is not None and end <= previous: raise ValueError('Nonmonotonic observation bins')
        previous = end
        value = row.get('hr')
        if value is not None and math.isfinite(value):
            last_value, last_at = float(value), end
            held, contribution = last_value, 1.
        else:
            age = (end - last_at) / 1000 if last_at is not None else math.inf
            contribution = weight(variant, age)
            held = last_value if contribution > 0 else None
        result.append({**row, 'hr_for_mean': held, 'hr_mean_weight': contribution})
    return result


def extract(rows, start, end):
    out = reference.extract(rows, start, end)
    values = [(row['hr_for_mean'], row['hr_mean_weight']) for row in rows
              if row.get('hr_for_mean') is not None and row.get('hr_mean_weight', 0) > 0]
    if values:
        out['hr_mean'] = float(np.average([v for v, _ in values], weights=[w for _, w in values]))
    return out
