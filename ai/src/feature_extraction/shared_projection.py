"""Offline 1 Hz candidate projection. Never used by live firmware or the old model.

Bins contain observations, not reconstructed raw sensor samples. Missing values
stay missing; neither labels nor reference ECG enter these calculations.
"""
from __future__ import annotations

import math
import numpy as np

VERSION = "shared-stress-1hz-v1"
PREPROCESSING = "completed-second-median-causal-gsr5-v1"
BIN_MS, WINDOW_MS, STEP_MS = 1000, 60000, 10000
FEATURES = (
    "gsr_change_mean", "gsr_change_std", "gsr_change_min", "gsr_change_max",
    "gsr_change_ptp", "gsr_change_slope", "gsr_change_median", "gsr_change_q25",
    "gsr_change_q75", "gsr_change_iqr", "gsr_change_energy",
    "gsr_change_diff_mean", "gsr_change_diff_max", "gsr_change_observed_ratio",
    "acc_norm_mean", "acc_norm_std", "acc_norm_min", "acc_norm_max",
    "acc_norm_ptp", "acc_norm_energy", "acc_x_std", "acc_y_std", "acc_z_std",
    "hr_observed_bins", "hr_observed_ratio", "hr_mean", "hr_std", "hr_min",
    "hr_max", "hr_ptp", "hr_slope", "hr_diff_mean",
)
CHANNELS = ("gsr", "ax", "ay", "az", "hr")


def bin_channel(times, values, *, available_at_end=False, minimum=None, maximum=None):
    """Median of finite observations in [end-1s,end); HR is available at end.

    All entries, including missing ones, count toward source observations. Strict
    timestamp order is checked before aggregation, so duplicate data is not hidden.
    """
    times, values = np.asarray(times, dtype=float), np.asarray(values, dtype=float)
    if times.ndim != 1 or times.shape != values.shape:
        raise ValueError("Channel time/value shape mismatch")
    if not np.isfinite(times).all() or np.any(times < 0) or np.any(np.diff(times) <= 0):
        raise ValueError("Channel timestamps must be finite, nonnegative and strictly increasing")
    ends = (np.ceil(times / BIN_MS) if available_at_end else np.floor(times / BIN_MS) + 1) * BIN_MS
    output = {}
    boundaries = np.r_[0, np.flatnonzero(np.diff(ends)) + 1, len(ends)]
    for left, right in zip(boundaries[:-1], boundaries[1:]):
        if left == right: continue
        end = ends[left]
        selected = values[left:right]
        valid = np.isfinite(selected)
        if minimum is not None: valid &= selected > minimum
        if maximum is not None: valid &= selected < maximum
        output[int(end)] = (float(np.median(selected[valid])) if valid.any() else None,
                            int(selected.size), int(valid.sum()))
    return output


def combine_channels(channels):
    """Keep all seconds on the observed timeline, including completely empty gaps."""
    ends = sorted({t for channel in channels.values() for t in channel})
    if not ends: return []
    rows = []
    for end in range(ends[0], ends[-1] + BIN_MS, BIN_MS):
        row = {"end_ms": end}
        for name in CHANNELS:
            value, count, valid = channels.get(name, {}).get(end, (None, 0, 0))
            row[name], row[name + "_source_count"], row[name + "_valid_count"] = value, count, valid
        rows.append(row)
    return rows


def relative_gsr(rows, state=None):
    """Absolute log ratio to first five positive observed seconds, then frozen.

    This is a dimensionless candidate change index, NOT conductance calibration.
    It deliberately discards polarity because ADC and conductance are not the
    same quantity. Does not assert physical equivalence between devices.
    """
    state = {} if state is None else state
    initial, baseline = state.get("initial", []), state.get("baseline")
    last_valid = state.get("last_valid")
    for row in rows:
        value = row["gsr"]
        if value is not None and value > 0:
            if last_valid is not None and row["end_ms"] - last_valid > 30000:
                initial, baseline = [], None
            if baseline is None:
                initial.append(value)
                if len(initial) == 5: baseline = float(np.median(initial))
            row["gsr_change"] = abs(math.log(value / baseline)) if baseline else None
            last_valid = row["end_ms"]
        else:
            row["gsr_change"] = None
        row["gsr_baseline_ready"] = baseline is not None
    state.update(initial=initial, baseline=baseline, last_valid=last_valid)
    return rows


def spans(start, end):
    """Timestamp windows, then one tail if needed; keep every short segment."""
    if end <= start: return []
    if end - start <= WINDOW_MS: return [(start, end)]
    windows = [(left, left + WINDOW_MS) for left in range(start, end - WINDOW_MS + 1, STEP_MS)]
    if windows[-1][1] != end: windows.append((end - WINDOW_MS, end))
    return windows


def _array(rows, name):
    return np.array([np.nan if r.get(name) is None else r[name] for r in rows], dtype=float)


def _stats(values):
    x = values[np.isfinite(values)]
    return ([float(np.mean(x)), float(np.std(x)), float(np.min(x)), float(np.max(x)),
             float(np.ptp(x))] if len(x) else [None] * 5)


def _slope(values, times):
    valid = np.isfinite(values)
    if valid.sum() < 2: return None
    t, x = times[valid], values[valid]
    t, x = t - t.mean(), x - x.mean()
    return float(np.dot(t, x) / np.dot(t, t))


def _diff(values, ends):
    # Never connect across a missing second or segment boundary.
    valid = np.isfinite(values[1:]) & np.isfinite(values[:-1]) & (np.diff(ends) == BIN_MS)
    return np.abs(np.diff(values)[valid])


def extract(rows, start, end):
    if not rows or end <= start: raise ValueError("Empty observation window")
    ends = np.array([r["end_ms"] for r in rows], dtype=float)
    if np.any(np.diff(ends) <= 0) or np.any(ends <= start) or np.any(ends > end):
        raise ValueError("Observations are outside the declared window")
    expected = max(1, math.ceil((end - start) / BIN_MS))
    t = (ends - start) / 1000
    g, h = _array(rows, "gsr_change"), _array(rows, "hr")
    xyz = np.column_stack([_array(rows, axis) for axis in ("ax", "ay", "az")])
    norm = np.linalg.norm(xyz, axis=1)  # Any missing axis makes norm missing.
    gv = g[np.isfinite(g)]
    gd, hd = _diff(g, ends), _diff(h, ends)
    quantiles = [float(v) for v in np.quantile(gv, [.5, .25, .75])] if len(gv) else [None] * 3
    gfeatures = [*_stats(g), _slope(g, t), *quantiles,
                 quantiles[2] - quantiles[1] if len(gv) else None,
                 float(np.mean(gv ** 2)) if len(gv) else None,
                 float(np.mean(gd)) if len(gd) else None,
                 float(np.max(gd)) if len(gd) else None, len(gv) / expected]
    nv = norm[np.isfinite(norm)]
    afeatures = [*_stats(norm), float(np.mean(nv ** 2)) if len(nv) else None,
                 *[_stats(xyz[:, i])[1] for i in range(3)]]
    hfeatures = [int(np.isfinite(h).sum()), float(np.isfinite(h).sum() / expected),
                 *_stats(h), _slope(h, t), float(np.mean(hd)) if len(hd) else None]
    result = dict(zip(FEATURES, gfeatures + afeatures + hfeatures, strict=True))
    if any(v is not None and not math.isfinite(v) for v in result.values()):
        raise ValueError("Nonfinite feature")
    return result
