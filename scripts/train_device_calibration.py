"""Offline audit, held-out validation, calibration & candidate export on ESP32-S3 device data.

Strictly preserves the production WESAD model (`wesad_lr_v1_folded`, `model_generated.h`,
`model_config.h`, `dataset_dataset.csv`, `raw_captures.jsonl`).
Uses session-level splits (5-fold Leave-One-Session-Out + chronological S1..S3 -> S4..S5)
with zero test leakage.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
WESAD_MODEL_PATH = ROOT / "ai/models/production/wesad_logistic_regression_v1.json"
RAW_CAPTURES_PATH = ROOT / "ai/data/collected/raw_captures.jsonl"
CAPTURES_LOG_PATH = ROOT / "ai/data/collected/captures_log.jsonl"
DEVICE_CSV_PATH = ROOT / "ai/data/collected/device_dataset.csv"

WESAD_NEUTRAL_EDA_US = 1.9574
WESAD_GRAVITY_REF = 9.7492342
WESAD_ACC_MEANS = {
    "acc_norm_mean": 9.7492342,
    "acc_x_mean": 2.5510299,
    "acc_y_mean": -0.7888136,
    "acc_z_mean": 1.5876733,
}

# Exact 36-feature order locked in model_generated.h and DATASET_COLUMNS
FEATURE_NAMES = [
    "eda_mean", "eda_std", "eda_min", "eda_max", "eda_ptp", "eda_slope",
    "eda_tonic_mean", "eda_tonic_std", "eda_phasic_mean", "eda_phasic_max",
    "eda_phasic_std", "eda_phasic_auc", "eda_scr_count", "eda_scr_amp_mean",
    "acc_norm_mean", "acc_norm_std", "acc_norm_min", "acc_norm_max",
    "acc_norm_ptp", "acc_norm_energy", "acc_motion_intensity",
    "acc_x_mean", "acc_x_std", "acc_y_mean", "acc_y_std", "acc_z_mean", "acc_z_std",
    "hr_valid_count", "hr_valid_ratio", "hr_is_valid",
    "hr_mean", "hr_std", "hr_min", "hr_max", "hr_ptp", "hr_slope",
]


def _sigmoid(z: np.ndarray) -> np.ndarray:
    z_clip = np.clip(z, -40.0, 40.0)
    return 1.0 / (1.0 + np.exp(-z_clip))


def fit_l2_logistic(
    X: np.ndarray,
    y: np.ndarray,
    reg_lambda: float = 20.0,
    w_prior: np.ndarray | None = None,
    balanced: bool = True,
    max_iter: int = 40,
) -> tuple[np.ndarray, float]:
    """Exact Newton-Raphson solver for L2-regularized (and prior-regularized) Logistic Regression."""
    n, d = X.shape
    y_f = y.astype(np.float64)
    if balanced:
        n1 = max(1, int(np.sum(y == 1)))
        n0 = max(1, int(np.sum(y == 0)))
        sw = np.where(y == 1, n / (2.0 * n1), n / (2.0 * n0))
    else:
        sw = np.ones(n, dtype=np.float64)

    w0 = np.zeros(d, dtype=np.float64) if w_prior is None else np.asarray(w_prior, dtype=np.float64)
    w = w0.copy()
    # Initialize bias from balanced prevalence
    pos_rate = float(np.sum(sw * y_f) / np.sum(sw))
    pos_rate = min(0.99, max(0.01, pos_rate))
    b = math.log(pos_rate / (1.0 - pos_rate))

    for _ in range(max_iter):
        z = X @ w + b
        p = _sigmoid(z)
        r = sw * (p - y_f)
        g_w = X.T @ r + reg_lambda * (w - w0)
        g_b = float(np.sum(r))
        g = np.concatenate([g_w, [g_b]])
        if float(np.max(np.abs(g))) < 1e-8:
            break

        w_diag = sw * p * (1.0 - p)
        H_ww = (X.T * w_diag) @ X + reg_lambda * np.eye(d)
        H_wb = X.T @ w_diag
        H_bb = float(np.sum(w_diag)) + 1e-6

        H = np.zeros((d + 1, d + 1), dtype=np.float64)
        H[:d, :d] = H_ww
        H[:d, d] = H_wb
        H[d, :d] = H_wb
        H[d, d] = H_bb

        step = np.linalg.solve(H, g)
        w -= step[:d]
        b -= float(step[d])

    return w, b


def fit_platt_calibrator(logits: np.ndarray, y: np.ndarray, balanced: bool = True) -> tuple[float, float]:
    """Fit 1D affine calibration z_cal = a * logit + b on training fold only."""
    z_mu = float(np.mean(logits))
    z_sd = max(1.0, float(np.std(logits)))
    z_norm = ((logits - z_mu) / z_sd).reshape(-1, 1)
    w, b = fit_l2_logistic(z_norm, y, reg_lambda=0.05, w_prior=None, balanced=balanced)
    a = float(w[0]) / z_sd
    b_orig = float(b) - a * z_mu
    return a, b_orig


def load_wesad_model(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert list(data["folded_weights"].keys()) == FEATURE_NAMES, "Feature order mismatch in WESAD JSON"
    return {
        "version": data["version"],
        "folded_bias": float(data["folded_bias"]),
        "folded_weights": np.array([float(data["folded_weights"][k]) for k in FEATURE_NAMES], dtype=np.float64),
        "original_intercept": float(data["original_intercept"]),
        "original_weights": np.array([float(data["original_weights"][k]) for k in FEATURE_NAMES], dtype=np.float64),
        "scaler_means": np.array([float(data["scaler_means"][k]) for k in FEATURE_NAMES], dtype=np.float64),
        "scaler_scales": np.array([float(data["scaler_scales"][k]) for k in FEATURE_NAMES], dtype=np.float64),
    }


def _mean_std(values: list[float]) -> tuple[float, float]:
    n = len(values)
    if n == 0:
        return 0.0, 0.0
    m = sum(values) / n
    var = sum((v - m) ** 2 for v in values) / n
    return m, math.sqrt(var)


def _linear_slope(values: list[float], dt_s: float = 1.0) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    t_mean = 0.5 * (n - 1) * dt_s
    num = sum((i * dt_s - t_mean) * v for i, v in enumerate(values))
    den = sum((i * dt_s - t_mean) ** 2 for i in range(n))
    return (num / den) if den > 1e-12 else 0.0


def extract_clean_features_for_window(
    win_samples: list[dict[str, Any]],
    eda_series: list[float],
    pin_acc_to_wesad_means: bool = True,
    resting_hr_fallback: float = 75.0,
) -> dict[str, float]:
    """Extract 36 features aligned with WESAD & C++ EdgeAiInference contracts."""
    n = len(win_samples)
    duration_s = max(1.0, float(n))
    duration_scale = 60.0 / duration_s

    # --- 1. EDA (14) ---
    eda_mean, eda_std = _mean_std(eda_series)
    eda_min = min(eda_series)
    eda_max = max(eda_series)
    eda_ptp = eda_max - eda_min
    eda_slope = _linear_slope(eda_series, dt_s=1.0)

    half_win = 2
    tonic: list[float] = []
    phasic: list[float] = []
    for i in range(n):
        lo = max(0, i - half_win)
        hi = min(n, i + half_win + 1)
        t_val = sum(eda_series[lo:hi]) / (hi - lo)
        tonic.append(t_val)
        phasic.append(max(0.0, eda_series[i] - t_val))

    eda_tonic_mean, eda_tonic_std = _mean_std(tonic)
    eda_phasic_mean, eda_phasic_std = _mean_std(phasic)
    eda_phasic_max = max(phasic) if phasic else 0.0
    eda_phasic_auc = sum(phasic) * duration_scale

    peaks: list[float] = []
    for i in range(1, n - 1):
        if phasic[i] >= 0.01 and phasic[i] > phasic[i - 1] and phasic[i] >= phasic[i + 1]:
            peaks.append(phasic[i])
    eda_scr_count = float(len(peaks)) * duration_scale
    eda_scr_amp_mean = (sum(peaks) / len(peaks)) if peaks else 0.0

    # --- 2. ACC (13) ---
    ax_list, ay_list, az_list, norm_list = [], [], [], []
    lx, ly, lz = 0.0, 0.0, 9.80665
    for s in win_samples:
        ax, ay, az = s.get("ax"), s.get("ay"), s.get("az")
        if all(isinstance(v, (int, float)) and math.isfinite(v) for v in (ax, ay, az)):
            lx, ly, lz = float(ax), float(ay), float(az)
        ax_list.append(lx)
        ay_list.append(ly)
        az_list.append(lz)
        norm_list.append(math.sqrt(lx * lx + ly * ly + lz * lz))

    raw_norm_mean, acc_norm_std = _mean_std(norm_list)
    raw_ax_mean, acc_x_std = _mean_std(ax_list)
    raw_ay_mean, acc_y_std = _mean_std(ay_list)
    raw_az_mean, acc_z_std = _mean_std(az_list)

    if pin_acc_to_wesad_means:
        # Match edge_ai_inference.h orientation invariance
        adj_norms = [WESAD_GRAVITY_REF + (v - raw_norm_mean) for v in norm_list]
        acc_norm_mean = WESAD_GRAVITY_REF
        acc_norm_min = min(adj_norms)
        acc_norm_max = max(adj_norms)
        acc_norm_ptp = acc_norm_max - acc_norm_min
        acc_norm_energy = sum(v * v for v in adj_norms) / n
        # WESAD definition: fraction of samples deviating > 0.5 m/s^2 from gravity ref
        acc_motion_intensity = sum(1 for v in norm_list if abs(v - raw_norm_mean) > 0.5) / n
        acc_x_mean = WESAD_ACC_MEANS["acc_x_mean"]
        acc_y_mean = WESAD_ACC_MEANS["acc_y_mean"]
        acc_z_mean = WESAD_ACC_MEANS["acc_z_mean"]
    else:
        acc_norm_mean = raw_norm_mean
        acc_norm_min = min(norm_list)
        acc_norm_max = max(norm_list)
        acc_norm_ptp = acc_norm_max - acc_norm_min
        acc_norm_energy = sum(v * v for v in norm_list) / n
        acc_motion_intensity = sum(1 for v in norm_list if abs(v - 9.80665) > 0.5) / n
        acc_x_mean, acc_y_mean, acc_z_mean = raw_ax_mean, raw_ay_mean, raw_az_mean

    # --- 3. HR & Validity (9) ---
    valid_hrs: list[float] = []
    raw_hrs: list[float | None] = []
    for s in win_samples:
        hr = s.get("hr_bpm")
        if isinstance(hr, (int, float)) and math.isfinite(hr) and 40.0 <= hr <= 200.0:
            raw_hrs.append(float(hr))
            valid_hrs.append(float(hr))
        else:
            raw_hrs.append(None)

    valid_count = len(valid_hrs)
    hr_valid_ratio = valid_count / n
    hr_is_valid = 1.0 if hr_valid_ratio >= 0.30 else 0.0
    hr_valid_count = hr_valid_ratio * 60.0

    if valid_count == 0:
        hr_mean = hr_min = hr_max = resting_hr_fallback
        hr_std = hr_ptp = hr_slope = 0.0
    else:
        mean_valid = sum(valid_hrs) / valid_count
        imputed: list[float] = []
        last_v: float | None = None
        stale = 0
        for v in raw_hrs:
            if v is not None:
                last_v = v
                stale = 0
                imputed.append(v)
            elif last_v is not None and stale < 15:
                stale += 1
                imputed.append(last_v)
            else:
                imputed.append(mean_valid)
        hr_mean, hr_std = _mean_std(imputed)
        hr_min = min(valid_hrs)
        hr_max = max(valid_hrs)
        hr_ptp = hr_max - hr_min
        hr_slope = _linear_slope(imputed, dt_s=1.0)

    return {
        "eda_mean": eda_mean, "eda_std": eda_std, "eda_min": eda_min,
        "eda_max": eda_max, "eda_ptp": eda_ptp, "eda_slope": eda_slope,
        "eda_tonic_mean": eda_tonic_mean, "eda_tonic_std": eda_tonic_std,
        "eda_phasic_mean": eda_phasic_mean, "eda_phasic_max": eda_phasic_max,
        "eda_phasic_std": eda_phasic_std, "eda_phasic_auc": eda_phasic_auc,
        "eda_scr_count": eda_scr_count, "eda_scr_amp_mean": eda_scr_amp_mean,
        "acc_norm_mean": acc_norm_mean, "acc_norm_std": acc_norm_std,
        "acc_norm_min": acc_norm_min, "acc_norm_max": acc_norm_max,
        "acc_norm_ptp": acc_norm_ptp, "acc_norm_energy": acc_norm_energy,
        "acc_motion_intensity": acc_motion_intensity,
        "acc_x_mean": acc_x_mean, "acc_x_std": acc_x_std,
        "acc_y_mean": acc_y_mean, "acc_y_std": acc_y_std,
        "acc_z_mean": acc_z_mean, "acc_z_std": acc_z_std,
        "hr_valid_count": hr_valid_count, "hr_valid_ratio": hr_valid_ratio,
        "hr_is_valid": hr_is_valid, "hr_mean": hr_mean, "hr_std": hr_std,
        "hr_min": hr_min, "hr_max": hr_max, "hr_ptp": hr_ptp, "hr_slope": hr_slope,
    }


def compute_causal_session_eda_map(batches_in_session: list[dict[str, Any]]) -> dict[int, list[float]]:
    """Compute causal GSR-ADC -> WESAD-scale EDA across batches in a single session.

    Never looks into future batches or other sessions, matching edge_ai_inference.h
    slow baseline behavior rather than resetting baseline on every 60s sliding window.
    """
    ordered_batches = sorted(batches_in_session, key=lambda b: int(b["window_start_ms"]))
    adc_init = False
    adc_fast = 1800.0
    last_accepted = 1800.0
    baseline_init = False
    baseline_sum = 0.0
    baseline_cnt = 0
    adc_baseline = 1800.0

    out: dict[int, list[float]] = {}
    for b in ordered_batches:
        eda_list: list[float] = []
        for s in b["samples"]:
            raw_val = s.get("gsr_raw")
            if isinstance(raw_val, (int, float)) and math.isfinite(raw_val) and 0 < raw_val < 4095:
                raw_adc = float(raw_val)
                if not adc_init:
                    adc_fast = last_accepted = raw_adc
                    adc_init = True
                else:
                    adc = last_accepted if abs(raw_adc - last_accepted) < 6.0 else raw_adc
                    last_accepted = raw_adc
                    adc_fast = 0.25 * adc + 0.75 * adc_fast
                if not baseline_init:
                    baseline_sum += last_accepted
                    baseline_cnt += 1
                    adc_baseline = baseline_sum / baseline_cnt
                    if baseline_cnt >= 15:
                        baseline_init = True
                elif abs(last_accepted - adc_baseline) <= 0.22 * max(150.0, adc_baseline):
                    adc_baseline = 0.994 * adc_baseline + 0.006 * last_accepted
                norm_base = max(150.0, adc_baseline)
                rel_shift = abs(adc_fast - norm_base) / norm_base
                tonic_shift = min(2.20, rel_shift * 3.2)
                phasic_jitter = min(1.50, (abs(last_accepted - adc_fast) / norm_base) * 4.0)
                eda_us = max(0.20, min(15.0, WESAD_NEUTRAL_EDA_US + tonic_shift + phasic_jitter))
            else:
                eda_us = WESAD_NEUTRAL_EDA_US
            eda_list.append(eda_us)
        out[int(b["batch_number"])] = eda_list
    return out


def audit_and_build_records() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    logs = [json.loads(l) for l in CAPTURES_LOG_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    raws = [json.loads(l) for l in RAW_CAPTURES_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    with DEVICE_CSV_PATH.open("r", encoding="utf-8", newline="") as f:
        csv_rows = list(csv.DictReader(f))

    assert len(logs) == len(raws) >= 16
    assert len(csv_rows) == sum(int(r["window_count"]) for r in raws)

    # Group by session for causal EDA computation
    by_sess: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in raws:
        by_sess[r["session_id"]].append(r)

    session_eda_maps: dict[int, list[float]] = {}
    session_overlap_issues = 0
    for sess, items in by_sess.items():
        session_eda_maps.update(compute_causal_session_eda_map(items))
        items_sorted = sorted(items, key=lambda x: x["window_start_ms"])
        for i in range(1, len(items_sorted)):
            if items_sorted[i]["window_start_ms"] <= items_sorted[i - 1]["window_end_ms"]:
                session_overlap_issues += 1

    # Audit metrics and build aligned window records
    records: list[dict[str, Any]] = []
    csv_cursor = 0
    total_samples = 0
    missing_counts = Counter()
    rail_counts = Counter()
    gap_gt_2500 = 0
    non_monotonic = 0
    dup_ts = 0
    tail_windows = 0
    gt_65s_windows = 0

    for batch in raws:
        bnum = int(batch["batch_number"])
        sess = str(batch["session_id"])
        lbl = int(batch["label"])
        ctx = str(batch["context"])
        subj = str(batch["subject_id"])
        samples = sorted(batch["samples"], key=lambda s: int(s["timestamp_ms"]))
        n = len(samples)
        total_samples += n
        eda_series = session_eda_maps[bnum]

        ts = [int(s["timestamp_ms"]) for s in samples]
        if ts != [int(s["timestamp_ms"]) for s in batch["samples"]]:
            non_monotonic += 1
        if len(ts) != len(set(ts)):
            dup_ts += 1
        for a, b_ts in zip(ts[:-1], ts[1:]):
            if b_ts - a > 2500:
                gap_gt_2500 += 1

        for s in samples:
            if s.get("hr_bpm") is None:
                missing_counts["hr_bpm"] += 1
            if s.get("gsr_raw") is None:
                missing_counts["gsr_raw"] += 1
            elif s["gsr_raw"] == 0 or s["gsr_raw"] >= 4095:
                rail_counts["gsr_rail"] += 1
            if s.get("gsr_delta") is None:
                missing_counts["gsr_delta"] += 1
            if s.get("ax") is None or s.get("ay") is None or s.get("az") is None:
                missing_counts["acc"] += 1
            if s.get("gx") is None or s.get("gy") is None or s.get("gz") is None:
                missing_counts["gyro"] += 1

        # Exact window indices matching save_labeled_capture
        win_indices: list[tuple[int, int, bool]] = []
        if n >= 60:
            for idx in range(0, n - 59, 10):
                win_indices.append((idx, idx + 60, False))
            if (n - 60) % 10 != 0:
                win_indices.append((n - 60, n, True))
        else:
            win_indices.append((0, n, False))

        assert len(win_indices) == int(batch["window_count"])

        for lo, hi, is_tail in win_indices:
            csv_row = csv_rows[csv_cursor]
            csv_cursor += 1
            win_samps = samples[lo:hi]
            win_eda = eda_series[lo:hi]
            span_s = (int(win_samps[-1]["timestamp_ms"]) - int(win_samps[0]["timestamp_ms"])) / 1000.0
            if is_tail:
                tail_windows += 1
            if span_s > 65.0:
                gt_65s_windows += 1

            assert str(win_samps[0]["timestamp_ms"]) == csv_row["window_start_ms"]
            assert str(win_samps[-1]["timestamp_ms"]) == csv_row["window_end_ms"]
            assert int(csv_row["label"]) == lbl

            csv_feats = np.array([float(csv_row[k]) for k in FEATURE_NAMES], dtype=np.float64)
            clean_pinned = extract_clean_features_for_window(win_samps, win_eda, pin_acc_to_wesad_means=True)
            clean_unpinned = extract_clean_features_for_window(win_samps, win_eda, pin_acc_to_wesad_means=False)

            gyros = [
                math.sqrt(float(s["gx"]) ** 2 + float(s["gy"]) ** 2 + float(s["gz"]) ** 2)
                for s in win_samps
                if all(isinstance(s.get(k), (int, float)) for k in ("gx", "gy", "gz"))
            ]
            gyro_rms = math.sqrt(sum(g * g for g in gyros) / len(gyros)) if gyros else 0.0

            records.append({
                "batch_number": bnum,
                "session_id": sess,
                "subject_id": subj,
                "label": lbl,
                "context": ctx,
                "is_tail_overlap": is_tail,
                "span_seconds": span_s,
                "window_start_ms": int(win_samps[0]["timestamp_ms"]),
                "window_end_ms": int(win_samps[-1]["timestamp_ms"]),
                "csv_features": csv_feats,
                "clean_pinned_features": np.array([clean_pinned[k] for k in FEATURE_NAMES], dtype=np.float64),
                "clean_unpinned_features": np.array([clean_unpinned[k] for k in FEATURE_NAMES], dtype=np.float64),
                "gyro_rms": gyro_rms,
            })

    assert csv_cursor == len(csv_rows)
    audit = {
        "batches": len(raws),
        "sessions": len(by_sess),
        "subjects": sorted({r["subject_id"] for r in raws}),
        "devices": sorted({r["device_id"] for r in raws}),
        "total_raw_samples": total_samples,
        "total_windows": len(records),
        "label_distribution": dict(Counter(r["label"] for r in records)),
        "context_distribution": dict(Counter(r["context"] for r in records)),
        "missing_samples": dict(missing_counts),
        "rail_samples": dict(rail_counts),
        "non_monotonic_batches": non_monotonic,
        "duplicate_timestamp_batches": dup_ts,
        "cross_batch_overlap_count": session_overlap_issues,
        "gaps_gt_2500ms": gap_gt_2500,
        "tail_high_overlap_windows": tail_windows,
        "windows_span_gt_65s": gt_65s_windows,
    }
    return audit, records


def compute_metrics(y_true: np.ndarray, y_pred: np.ndarray, contexts: list[str]) -> dict[str, Any]:
    y_true = np.asarray(y_true, dtype=int)
    y_pred = np.asarray(y_pred, dtype=int)
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))

    acc = (tp + tn) / len(y_true) if len(y_true) else 0.0
    prec1 = tp / (tp + fp) if (tp + fp) else 0.0
    rec1 = tp / (tp + fn) if (tp + fn) else 0.0
    f1_1 = (2 * prec1 * rec1 / (prec1 + rec1)) if (prec1 + rec1) else 0.0
    prec0 = tn / (tn + fn) if (tn + fn) else 0.0
    rec0 = tn / (tn + fp) if (tn + fp) else 0.0
    f1_0 = (2 * prec0 * rec0 / (prec0 + rec0)) if (prec0 + rec0) else 0.0

    # Per-context error breakdown
    ctx_stats: dict[str, dict[str, Any]] = {}
    for ctx_name in ("rest", "active", "stress_mild", "stress_high"):
        idx = [i for i, c in enumerate(contexts) if c == ctx_name]
        if not idx:
            continue
        yt = y_true[idx]
        yp = y_pred[idx]
        if ctx_name in ("rest", "active"):
            fa = int(np.sum(yp == 1))
            ctx_stats[ctx_name] = {"windows": len(idx), "false_alerts": fa, "false_alert_rate": fa / len(idx)}
        else:
            fn_c = int(np.sum(yp == 0))
            ctx_stats[ctx_name] = {"windows": len(idx), "false_negatives": fn_c, "recall": 1.0 - (fn_c / len(idx))}

    return {
        "windows": int(len(y_true)),
        "accuracy": acc,
        "f1_macro": 0.5 * (f1_0 + f1_1),
        "stress_f1": f1_1,
        "non_stress_f1": f1_0,
        "precision_stress": prec1,
        "recall_stress": rec1,
        "confusion_matrix": [[tn, fp], [fn, tp]],
        "false_alert_rate_overall": fp / (tn + fp) if (tn + fp) else 0.0,
        "context_breakdown": ctx_stats,
    }


def evaluate_models_on_split(
    records: list[dict[str, Any]],
    wesad: dict[str, Any],
    folds: list[tuple[str, list[int], list[int]]],
) -> dict[str, Any]:
    y_all = np.array([r["label"] for r in records], dtype=int)
    contexts_all = [r["context"] for r in records]
    X_csv = np.vstack([r["csv_features"] for r in records])
    X_pin = np.vstack([r["clean_pinned_features"] for r in records])
    X_unpin = np.vstack([r["clean_unpinned_features"] for r in records])

    # Pin 4 ACC means for C++ comparison on raw CSV
    X_csv_pin = X_csv.copy()
    for col, val in WESAD_ACC_MEANS.items():
        X_csv_pin[:, FEATURE_NAMES.index(col)] = val

    w_wesad = wesad["folded_weights"]
    b_wesad = wesad["folded_bias"]
    w_wesad_std = wesad["original_weights"]
    eda_idx = [i for i, f in enumerate(FEATURE_NAMES) if f.startswith("eda_")]
    acc_idx = [i for i, f in enumerate(FEATURE_NAMES) if f.startswith("acc_")]
    hr_idx = [i for i, f in enumerate(FEATURE_NAMES) if f.startswith("hr_")]
    eda_acc_idx = eda_idx + acc_idx
    eda_hr_idx = eda_idx + hr_idx
    orient_cols = {"acc_norm_mean", "acc_x_mean", "acc_y_mean", "acc_z_mean"}
    no_orient_idx = [i for i, f in enumerate(FEATURE_NAMES) if f not in orient_cols]
    hr_mean_idx = FEATURE_NAMES.index("hr_mean")

    model_preds: dict[str, dict[int, int]] = defaultdict(dict)
    model_probs: dict[str, dict[int, float]] = defaultdict(dict)
    per_fold_details: dict[str, dict[str, Any]] = defaultdict(dict)

    for fold_name, train_idx, test_idx in folds:
        y_tr, y_te = y_all[train_idx], y_all[test_idx]
        ctx_te = [contexts_all[i] for i in test_idx]

        # 0. Majority baseline (from train)
        maj = 1 if np.sum(y_tr == 1) > np.sum(y_tr == 0) else 0
        preds_maj = np.full(len(test_idx), maj, dtype=int)

        # 1. Simple HR threshold rule (fit strictly on train fold maximizing balanced accuracy)
        best_hr_th, best_ba = 90.0, -1.0
        tr_hr = X_pin[train_idx, hr_mean_idx]
        for th in np.linspace(75.0, 115.0, 41):
            p = (tr_hr >= th).astype(int)
            tp = np.sum((y_tr == 1) & (p == 1))
            tn = np.sum((y_tr == 0) & (p == 0))
            ba = 0.5 * (tp / max(1, np.sum(y_tr == 1)) + tn / max(1, np.sum(y_tr == 0)))
            if ba > best_ba:
                best_ba, best_hr_th = ba, float(th)
        preds_rule = (X_pin[test_idx, hr_mean_idx] >= best_hr_th).astype(int)

        # 2. WESAD Unchanged (Raw CSV)
        z_wesad_csv = b_wesad + X_csv[test_idx] @ w_wesad
        preds_wesad_csv = (z_wesad_csv >= 0.0).astype(int)

        # 3. WESAD Unchanged + Pinned ACC (C++ behavior on CSV)
        z_wesad_csv_pin = b_wesad + X_csv_pin[test_idx] @ w_wesad
        preds_wesad_csv_pin = (z_wesad_csv_pin >= 0.0).astype(int)

        # 4. WESAD Unchanged on Clean Recomputed Features (fixed motion_intensity + causal EDA + pinned ACC)
        z_wesad_clean_tr = b_wesad + X_pin[train_idx] @ w_wesad
        z_wesad_clean_te = b_wesad + X_pin[test_idx] @ w_wesad
        preds_wesad_clean = (z_wesad_clean_te >= 0.0).astype(int)

        # 5. Platt / Threshold Calibration on WESAD Logits (fit strictly on train fold)
        platt_a, platt_b = fit_platt_calibrator(z_wesad_clean_tr, y_tr, balanced=True)
        z_platt_te = platt_a * z_wesad_clean_te + platt_b
        preds_platt = (z_platt_te >= 0.0).astype(int)

        # Standardize features strictly on train fold for ML models 6-8
        mu_tr = np.mean(X_unpin[train_idx], axis=0)
        sd_tr = np.std(X_unpin[train_idx], axis=0)
        sd_tr = np.where(sd_tr < 1e-6, 1.0, sd_tr)
        X_tr_std = (X_unpin[train_idx] - mu_tr) / sd_tr
        X_te_std = (X_unpin[test_idx] - mu_tr) / sd_tr

        # Standardize orientation-pinned features strictly on train fold for WESAD prior FT
        mu_pin_tr = np.mean(X_pin[train_idx], axis=0)
        sd_pin_tr = np.where(np.std(X_pin[train_idx], axis=0) < 1e-6, 1.0, np.std(X_pin[train_idx], axis=0))
        X_pin_tr_std = (X_pin[train_idx] - mu_pin_tr) / sd_pin_tr
        X_pin_te_std = (X_pin[test_idx] - mu_pin_tr) / sd_pin_tr

        # 6. Prior-regularized Fine-Tuned LR around WESAD standardized weights on pinned ACC (lambda=10)
        w_ft, b_ft = fit_l2_logistic(X_pin_tr_std, y_tr, reg_lambda=10.0, w_prior=w_wesad_std, balanced=True)
        z_ft_te = X_pin_te_std @ w_ft + b_ft
        preds_ft = (z_ft_te >= 0.0).astype(int)

        # 7. Device L2 Logistic Regression from scratch (strong regularization C=0.05 -> lambda=20)
        w_dev, b_dev = fit_l2_logistic(X_tr_std, y_tr, reg_lambda=20.0, w_prior=None, balanced=True)
        z_dev_te = X_te_std @ w_dev + b_dev
        preds_dev = (z_dev_te >= 0.0).astype(int)

        # 8. Orientation-invariant L2 LR (drops acc_norm_mean, acc_x/y/z_mean -> 32 features)
        w_no, b_no = fit_l2_logistic(X_tr_std[:, no_orient_idx], y_tr, reg_lambda=20.0, w_prior=None, balanced=True)
        z_no_te = X_te_std[:, no_orient_idx] @ w_no + b_no
        preds_no = (z_no_te >= 0.0).astype(int)

        # 8b. Hybrid blends: 50/50 and 30/70 (WESAD Platt-calibrated + Real Device NoOrient32)
        z_platt_clip = np.clip(z_platt_te, -12.0, 12.0)
        z_no_clip = np.clip(z_no_te, -12.0, 12.0)
        z_hybrid50_te = 0.50 * z_platt_clip + 0.50 * z_no_clip
        preds_hybrid50 = (z_hybrid50_te >= 0.0).astype(int)
        z_hybrid30_te = 0.30 * z_platt_clip + 0.70 * z_no_clip
        preds_hybrid30 = (z_hybrid30_te >= 0.0).astype(int)

        # 9. Modality ablations on REAL_P01 (EDA+ACC, EDA+HR, ACC-only, EDA-only, HR-only)
        w_ea, b_ea = fit_l2_logistic(X_tr_std[:, eda_acc_idx], y_tr, reg_lambda=20.0, w_prior=None, balanced=True)
        z_ea_te = X_te_std[:, eda_acc_idx] @ w_ea + b_ea
        preds_ea = (z_ea_te >= 0.0).astype(int)

        w_eh, b_eh = fit_l2_logistic(X_tr_std[:, eda_hr_idx], y_tr, reg_lambda=20.0, w_prior=None, balanced=True)
        z_eh_te = X_te_std[:, eda_hr_idx] @ w_eh + b_eh
        preds_eh = (z_eh_te >= 0.0).astype(int)

        w_acc, b_acc = fit_l2_logistic(X_tr_std[:, acc_idx], y_tr, reg_lambda=20.0, w_prior=None, balanced=True)
        z_acc_te = X_te_std[:, acc_idx] @ w_acc + b_acc
        preds_acc = (z_acc_te >= 0.0).astype(int)

        w_eda, b_eda = fit_l2_logistic(X_tr_std[:, eda_idx], y_tr, reg_lambda=20.0, w_prior=None, balanced=True)
        z_eda_te = X_te_std[:, eda_idx] @ w_eda + b_eda
        preds_eda = (z_eda_te >= 0.0).astype(int)

        w_hr, b_hr = fit_l2_logistic(X_tr_std[:, hr_idx], y_tr, reg_lambda=20.0, w_prior=None, balanced=True)
        z_hr_te = X_te_std[:, hr_idx] @ w_hr + b_hr
        preds_hr = (z_hr_te >= 0.0).astype(int)

        fold_outputs = {
            "B0_Majority": (preds_maj, np.zeros(len(test_idx))),
            "B1_Rule_HR_Threshold": (preds_rule, X_pin[test_idx, hr_mean_idx] - best_hr_th),
            "B2_WESAD_Unchanged_RawCSV": (preds_wesad_csv, z_wesad_csv),
            "B3_WESAD_PinnedACC_RawCSV": (preds_wesad_csv_pin, z_wesad_csv_pin),
            "S1_WESAD_CleanFeatures": (preds_wesad_clean, z_wesad_clean_te),
            "S2_WESAD_PlattCalibrated": (preds_platt, z_platt_te),
            "S3_FineTuned_WESAD_Prior_L2": (preds_ft, z_ft_te),
            "S4_Device_L2_LR_All36": (preds_dev, z_dev_te),
            "S4b_Device_L2_LR_NoOrient32": (preds_no, z_no_te),
            "H1_Hybrid50_WESADPlatt_RealNoOrient32": (preds_hybrid50, z_hybrid50_te),
            "H2_Hybrid30_70_WESADPlatt_RealNoOrient32": (preds_hybrid30, z_hybrid30_te),
            "S5_Ablation_EDA_ACC_27": (preds_ea, z_ea_te),
            "S6_Ablation_EDA_HR_23": (preds_eh, z_eh_te),
            "S7_Ablation_ACC_Only_13": (preds_acc, z_acc_te),
            "S8_Ablation_EDA_Only_14": (preds_eda, z_eda_te),
            "S9_Ablation_HR_Only_9": (preds_hr, z_hr_te),
        }

        for mname, (preds, logits) in fold_outputs.items():
            probs = _sigmoid(logits)
            for idx_pos, g_idx in enumerate(test_idx):
                model_preds[mname][g_idx] = int(preds[idx_pos])
                model_probs[mname][g_idx] = float(probs[idx_pos])
            per_fold_details[mname][fold_name] = compute_metrics(y_te, preds, ctx_te)

    # Aggregate out-of-fold metrics
    test_indices_sorted = sorted(next(iter(model_preds.values())).keys())
    y_eval = y_all[test_indices_sorted]
    ctx_eval = [contexts_all[i] for i in test_indices_sorted]

    summary: dict[str, Any] = {}
    for mname, pred_map in model_preds.items():
        yp = np.array([pred_map[i] for i in test_indices_sorted], dtype=int)
        summary[mname] = {
            "overall": compute_metrics(y_eval, yp, ctx_eval),
            "per_fold": per_fold_details[mname],
        }
    return summary


def export_candidate_header(
    out_path: Path,
    model_version: str,
    folded_weights: np.ndarray,
    folded_bias: float,
    held_out_summary: dict[str, Any],
    notes: str,
    platt_a: float = 0.118249,
    platt_b: float = -2.508733,
    hybrid_wesad_weight: float = 0.30,
    hybrid_branch_clamp: float = 12.0,
    hybrid_model_version: str = "wesad_v1_plus_real_p01_hybrid30_70",
) -> None:
    lines = [
        "#pragma once",
        "",
        "// ============================================================================",
        "// CANDIDATE EDGE AI MODEL HEADER (DO NOT OVERWRITE model_generated.h)",
        f"// Version: {model_version}",
        "// Exported: 2026-11-29 | Dataset: REAL_P01 / ESP32-001",
        f"// Notes: {notes}",
        "// ============================================================================",
        "",
        f'#define CANDIDATE_MODEL_VERSION "{model_version}"',
        f'#define HYBRID_MODEL_VERSION "{hybrid_model_version}"',
        "constexpr int CANDIDATE_FEATURE_COUNT = 36;",
        f"constexpr float CANDIDATE_FOLDED_BIAS = {folded_bias:.8f}f;",
        "constexpr float CANDIDATE_DECISION_THRESHOLD = 0.50f;",
        "constexpr float CANDIDATE_LOGIT_THRESHOLD = 0.0f;",
        f"constexpr float HYBRID_WESAD_PLATT_A = {platt_a:.8f}f;",
        f"constexpr float HYBRID_WESAD_PLATT_B = {platt_b:.8f}f;",
        f"constexpr float HYBRID_WESAD_WEIGHT = {hybrid_wesad_weight:.4f}f;",
        f"constexpr float HYBRID_BRANCH_LOGIT_CLAMP = {hybrid_branch_clamp:.2f}f;",
        "",
        "static const float CANDIDATE_FOLDED_WEIGHTS[CANDIDATE_FEATURE_COUNT] = {",
    ]
    for i, (fname, wval) in enumerate(zip(FEATURE_NAMES, folded_weights)):
        comma = "," if i + 1 < len(FEATURE_NAMES) else ""
        lines.append(f"    {float(wval):.8f}f{comma}  // [{i:2d}] {fname}")
    lines.extend([
        "};",
        "",
        "#include <math.h>",
        "",
        "inline float candidate_compute_logit(const float* raw_features) {",
        "    if (!raw_features) return -100.0f;",
        "    float z = CANDIDATE_FOLDED_BIAS;",
        "    for (int i = 0; i < CANDIDATE_FEATURE_COUNT; ++i) {",
        "        z += CANDIDATE_FOLDED_WEIGHTS[i] * raw_features[i];",
        "    }",
        "    return z;",
        "}",
        "",
        "inline float candidate_predict_probability(const float* raw_features) {",
        "    float z = candidate_compute_logit(raw_features);",
        "    if (isnan(z)) return 0.0f;",
        "    if (z > 16.0f) return 1.0f;",
        "    if (z < -16.0f) return 0.0f;",
        "    return 1.0f / (1.0f + expf(-z));",
        "}",
        "",
        "inline float hybrid_clamp_logit(float z) {",
        "    if (isnan(z)) return 0.0f;",
        "    if (z > HYBRID_BRANCH_LOGIT_CLAMP) return HYBRID_BRANCH_LOGIT_CLAMP;",
        "    if (z < -HYBRID_BRANCH_LOGIT_CLAMP) return -HYBRID_BRANCH_LOGIT_CLAMP;",
        "    return z;",
        "}",
        "",
        "inline float hybrid_compute_logit(float wesad_logit, const float* raw_features) {",
        "    float z_platt = hybrid_clamp_logit(HYBRID_WESAD_PLATT_A * wesad_logit + HYBRID_WESAD_PLATT_B);",
        "    // OOD guard: ESP32 uncalibrated EDA stays in [0.2, 4.5] uS; fallback to calibrated WESAD if calibrated GSR exceeds training domain",
        "    if (!raw_features || raw_features[0] > 4.5f || raw_features[8] > 0.60f) {",
        "        return z_platt;",
        "    }",
        "    float z_dev = hybrid_clamp_logit(candidate_compute_logit(raw_features));",
        "    return HYBRID_WESAD_WEIGHT * z_platt + (1.0f - HYBRID_WESAD_WEIGHT) * z_dev;",
        "}",
        "",
    ])
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "ai/models/device/real-p01-v1")
    parser.add_argument(
        "--export-candidate-header",
        type=Path,
        default=ROOT / "ai/edge_firmware/include/model_generated_real_p01_v1.h",
    )
    args = parser.parse_args()

    wesad = load_wesad_model(WESAD_MODEL_PATH)
    audit, records = audit_and_build_records()

    # Build session index map dynamically in chronological appearance order
    sessions_ordered: list[str] = []
    for r in records:
        if r["session_id"] not in sessions_ordered:
            sessions_ordered.append(r["session_id"])
    sess_indices = {s: [i for i, r in enumerate(records) if r["session_id"] == s] for s in sessions_ordered}

    # Fold set 1: N-fold Leave-One-Session-Out (all windows)
    loso_folds = []
    for s in sessions_ordered:
        te = sess_indices[s]
        tr = [i for i in range(len(records)) if records[i]["session_id"] != s]
        loso_folds.append((s[:13], tr, te))

    # Fold set 2: N-fold Leave-One-Session-Out excluding trailing 59s-overlap windows
    non_tail_idx = {i for i, r in enumerate(records) if not r["is_tail_overlap"]}
    loso_clean_folds = []
    for s in sessions_ordered:
        te = [i for i in sess_indices[s] if i in non_tail_idx]
        tr = [i for i in range(len(records)) if records[i]["session_id"] != s and i in non_tail_idx]
        loso_clean_folds.append((s[:13], tr, te))

    # Fold set 3: Strict chronological split S1+S2+S3 train -> S4..S_last held-out test
    train_early = [i for s in sessions_ordered[:3] for i in sess_indices[s]]
    test_late = [i for s in sessions_ordered[3:] for i in sess_indices[s]]
    chrono_folds = [("S4_Slast_held_out", train_early, test_late)]

    print("=== DATA AUDIT SUMMARY ===")
    print(json.dumps(audit, indent=2, ensure_ascii=False))

    res_loso = evaluate_models_on_split(records, wesad, loso_folds)
    res_loso_clean = evaluate_models_on_split(records, wesad, loso_clean_folds)
    res_chrono = evaluate_models_on_split(records, wesad, chrono_folds)

    def print_table(title: str, res: dict[str, Any]) -> None:
        print(f"\n=== {title} ===")
        print(f"{'Model':30s} | {'Acc':>6s} | {'MacF1':>6s} | {'StrF1':>6s} | {'Prec':>6s} | {'Rec':>6s} | {'FA_rest':>7s} | {'FA_act':>7s} | {'CM':16s}")
        print("-" * 112)
        for mname, mdata in res.items():
            ov = mdata["overall"]
            cb = ov["context_breakdown"]
            fa_rest = cb.get("rest", {}).get("false_alert_rate", float("nan"))
            fa_act = cb.get("active", {}).get("false_alert_rate", float("nan"))
            print(
                f"{mname:30s} | {100*ov['accuracy']:5.2f}% | {100*ov['f1_macro']:5.2f}% | {100*ov['stress_f1']:5.2f}% | "
                f"{100*ov['precision_stress']:5.2f}% | {100*ov['recall_stress']:5.2f}% | {100*fa_rest:6.2f}% | {100*fa_act:6.2f}% | {str(ov['confusion_matrix']):16s}"
            )

    print_table("5-FOLD LEAVE-ONE-SESSION-OUT (ALL 392 WINDOWS)", res_loso)
    print_table("5-FOLD LEAVE-ONE-SESSION-OUT (376 NON-TAIL WINDOWS)", res_loso_clean)
    print_table("CHRONOLOGICAL HELD-OUT TEST (S1..S3 TRAIN -> S4..S5 TEST, 142 WINDOWS)", res_chrono)

    # Fit candidate model on all non-tail REAL_P01 windows (for artifact inspection + parity test)
    # Candidate: S4_Device_L2_LR_All36 (or S3_FineTuned_WESAD_Prior_L2 depending on validation winner)
    all_idx = sorted(non_tail_idx)
    X_all = np.vstack([records[i]["clean_unpinned_features"] for i in all_idx])
    y_all = np.array([records[i]["label"] for i in all_idx], dtype=int)
    mu = np.mean(X_all, axis=0)
    sd = np.where(np.std(X_all, axis=0) < 1e-6, 1.0, np.std(X_all, axis=0))
    X_std = (X_all - mu) / sd
    w_cand_std, b_cand_std = fit_l2_logistic(X_std, y_all, reg_lambda=20.0, w_prior=None, balanced=True)
    w_cand_folded = w_cand_std / sd
    b_cand_folded = float(b_cand_std - np.sum(w_cand_std * mu / sd))

    # Also compute orientation-invariant (32 features zeroing 4 acc mean weights) artifact
    orient_cols = {"acc_norm_mean", "acc_x_mean", "acc_y_mean", "acc_z_mean"}
    no_orient_idx = [i for i, f in enumerate(FEATURE_NAMES) if f not in orient_cols]
    w_no_sub, b_no_sub = fit_l2_logistic(
        X_std[:, no_orient_idx], y_all, reg_lambda=20.0, w_prior=None, balanced=True
    )
    w_no_std = np.zeros(len(FEATURE_NAMES), dtype=np.float64)
    for k_i, col_i in enumerate(no_orient_idx):
        w_no_std[col_i] = w_no_sub[k_i]
    w_no_folded = w_no_std / sd
    b_no_folded = float(b_no_sub - np.sum(w_no_std * mu / sd))

    X_pin_all = np.vstack([records[i]["clean_pinned_features"] for i in all_idx])
    mu_p = np.mean(X_pin_all, axis=0)
    sd_p = np.where(np.std(X_pin_all, axis=0) < 1e-6, 1.0, np.std(X_pin_all, axis=0))
    X_pin_std = (X_pin_all - mu_p) / sd_p
    w_ft_std, b_ft_std = fit_l2_logistic(
        X_pin_std, y_all, reg_lambda=10.0, w_prior=wesad["original_weights"], balanced=True
    )
    w_ft_folded = w_ft_std / sd_p
    b_ft_folded = float(b_ft_std - np.sum(w_ft_std * mu_p / sd_p))

    z_wesad_all = wesad["folded_bias"] + X_pin_all @ wesad["folded_weights"]
    platt_a_all, platt_b_all = fit_platt_calibrator(z_wesad_all, y_all, balanced=True)


    # Evaluate if candidate meets promotion criteria
    best_loso_f1 = res_loso_clean["S4b_Device_L2_LR_NoOrient32"]["overall"]["stress_f1"]
    best_chrono_f1 = res_chrono["S4b_Device_L2_LR_NoOrient32"]["overall"]["stress_f1"]
    wesad_loso_f1 = res_loso_clean["B2_WESAD_Unchanged_RawCSV"]["overall"]["stress_f1"]

    args.output_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "version": "real-p01-v1",
        "generated_at": datetime.now(timezone(timedelta(hours=7))).isoformat(),
        "scope_warning": "Single-subject (REAL_P01), ESP32-001 only; NOT multi-subject generalization or clinical/ASD diagnosis.",
        "audit": audit,
        "loso_session_all_392": res_loso,
        "loso_session_clean_376": res_loso_clean,
        "chronological_s4_s5_held_out": res_chrono,
        "candidate_artifact_l2_c005": {
            "model_version": "real_p01_lr_l2_v1_candidate",
            "regularization": "L2 lambda=20.0 (C=0.05), class_weight=balanced",
            "folded_bias": b_cand_folded,
            "folded_weights": {k: float(v) for k, v in zip(FEATURE_NAMES, w_cand_folded)},
            "scaler_means": {k: float(v) for k, v in zip(FEATURE_NAMES, mu)},
            "scaler_scales": {k: float(v) for k, v in zip(FEATURE_NAMES, sd)},
        },
        "candidate_artifact_wesad_prior_ft": {
            "model_version": "real_p01_wesad_prior_ft_v1_candidate",
            "regularization": "L2 prior around WESAD lambda=10.0 (C=0.1), class_weight=balanced",
            "folded_bias": b_ft_folded,
            "folded_weights": {k: float(v) for k, v in zip(FEATURE_NAMES, w_ft_folded)},
        },
        "promotion_check": {
            "clean_loso_stress_f1": best_loso_f1,
            "wesad_loso_stress_f1": wesad_loso_f1,
            "chrono_heldout_stress_f1": best_chrono_f1,
        },
    }
    report_path = args.output_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    report["candidate_artifact_noorient32_c005"] = {
        "model_version": "real_p01_lr_noorient32_v1_candidate",
        "regularization": "L2 lambda=20.0 (C=0.05), class_weight=balanced, 4 ACC orientation means zeroed",
        "folded_bias": b_no_folded,
        "folded_weights": {k: float(v) for k, v in zip(FEATURE_NAMES, w_no_folded)},
        "scaler_means": {k: float(v) for k, v in zip(FEATURE_NAMES, mu)},
        "scaler_scales": {k: float(v) for k, v in zip(FEATURE_NAMES, sd)},
    }
    report["hybrid_artifact_50_50"] = {
        "model_version": "wesad_v1_plus_real_p01_hybrid50",
        "blend": "0.50 * clip(platt_a * z_wesad + platt_b, -12, 12) + 0.50 * clip(z_real_noorient32, -12, 12)",
        "platt_a": float(platt_a_all),
        "platt_b": float(platt_b_all),
        "equivalent_logit_offset": float(-platt_b_all / platt_a_all),
        "equivalent_logit_temp": float(1.0 / platt_a_all),
        "wesad_weight": 0.50,
        "branch_logit_clamp": 12.0,
    }
    report["hybrid_artifact_active_30_70"] = {
        "model_version": "wesad_v1_plus_real_p01_hybrid30_70",
        "blend": "0.30 * clip(platt_a * z_wesad + platt_b, -12, 12) + 0.70 * clip(z_real_noorient32, -12, 12)",
        "platt_a": float(platt_a_all),
        "platt_b": float(platt_b_all),
        "equivalent_logit_offset": float(-platt_b_all / platt_a_all),
        "equivalent_logit_temp": float(1.0 / platt_a_all),
        "wesad_weight": 0.30,
        "branch_logit_clamp": 12.0,
    }
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Export separate orientation-invariant candidate + hybrid header (NEVER touches model_generated.h)
    export_candidate_header(
        args.export_candidate_header,
        model_version="real_p01_lr_noorient32_v1_candidate",
        folded_weights=w_no_folded,
        folded_bias=b_no_folded,
        held_out_summary=res_chrono["H2_Hybrid30_70_WESADPlatt_RealNoOrient32"]["overall"],
        notes="Orientation-invariant L2 candidate + 30/70 WESAD Platt / Real hybrid trial; keep model_generated.h intact.",
        platt_a=platt_a_all,
        platt_b=platt_b_all,
        hybrid_wesad_weight=0.30,
        hybrid_branch_clamp=12.0,
        hybrid_model_version="wesad_v1_plus_real_p01_hybrid30_70",
    )
    print(f"\nSaved report -> {report_path}")
    print(f"Saved candidate C++ header -> {args.export_candidate_header}")


if __name__ == "__main__":
    main()
