from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import train_device_calibration as tdc

REPORT_PATH = ROOT / "ai/models/device/real-p01-v1/report.json"
CANDIDATE_HEADER_PATH = ROOT / "ai/edge_firmware/include/model_generated_real_p01_v1.h"
PROD_HEADER_PATH = ROOT / "ai/edge_firmware/include/model_generated.h"
PROD_JSON_PATH = ROOT / "ai/models/production/wesad_logistic_regression_v1.json"


@pytest.mark.skipif(
    not tdc.CAPTURES_LOG_PATH.is_file(),
    reason="Local collected device dataset is gitignored and absent in CI",
)
def test_audit_and_zero_leakage_splits() -> None:
    audit, records = tdc.audit_and_build_records()
    assert audit["batches"] >= 16
    assert audit["sessions"] >= 5
    assert "REAL_P01" in audit["subjects"]
    assert "ESP32-001" in audit["devices"]
    assert audit["total_raw_samples"] >= 4632
    assert audit["total_windows"] == len(records) >= 392
    assert sum(audit["label_distribution"].values()) == audit["total_windows"]
    assert audit["cross_batch_overlap_count"] == 0
    assert audit["non_monotonic_batches"] == 0
    assert audit["tail_high_overlap_windows"] >= 16

    non_tail = [i for i, r in enumerate(records) if not r["is_tail_overlap"]]
    assert len(non_tail) == audit["total_windows"] - audit["tail_high_overlap_windows"]

    # Check N-fold Leave-One-Session-Out disjointness
    sessions = []
    seen = set()
    for r in records:
        if r["session_id"] not in seen:
            seen.add(r["session_id"])
            sessions.append(r["session_id"])
    assert len(sessions) == audit["sessions"]

    for held_sess in sessions:
        train_idx = [i for i, r in enumerate(records) if r["session_id"] != held_sess]
        test_idx = [i for i, r in enumerate(records) if r["session_id"] == held_sess]
        assert set(train_idx).isdisjoint(set(test_idx))
        train_batches = {records[i]["batch_number"] for i in train_idx}
        test_batches = {records[i]["batch_number"] for i in test_idx}
        assert train_batches.isdisjoint(test_batches)

    # Check chronological split S1..S3 -> S4..S_last has zero session/batch leakage
    early = [i for i, r in enumerate(records) if r["session_id"] in sessions[:3]]
    late = [i for i, r in enumerate(records) if r["session_id"] in sessions[3:]]
    assert len(late) >= 142
    assert set(early).isdisjoint(set(late))
    assert max(records[i]["batch_number"] for i in early) < min(
        records[i]["batch_number"] for i in late
    )


def test_l2_logistic_solver_separates_synthetic_data() -> None:
    rng = np.random.default_rng(42)
    X_neg = rng.normal(loc=-1.5, scale=0.6, size=(40, 4))
    X_pos = rng.normal(loc=1.5, scale=0.6, size=(20, 4))
    X = np.vstack([X_neg, X_pos])
    y = np.array([0] * 40 + [1] * 20, dtype=int)
    w, b = tdc.fit_l2_logistic(X, y, reg_lambda=1.0, balanced=True)
    probs = tdc._sigmoid(X @ w + b)
    acc = float(np.mean((probs >= 0.5).astype(int) == y))
    assert acc >= 0.95


def test_candidate_header_matches_report_and_preserves_wesad_prod() -> None:
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    cand = report["candidate_artifact_noorient32_c005"]
    header_txt = CANDIDATE_HEADER_PATH.read_text(encoding="utf-8")

    assert '#define CANDIDATE_MODEL_VERSION "real_p01_lr_noorient32_v1_candidate"' in header_txt
    m_bias = re.search(r"CANDIDATE_FOLDED_BIAS\s*=\s*([-0-9.eE+]+)f", header_txt)
    assert m_bias is not None
    assert math.isclose(float(m_bias.group(1)), cand["folded_bias"], abs_tol=1e-6)

    weights = [
        float(val)
        for val in re.findall(r"^\s*([-0-9.eE+]+)f,\s*//\s*\[", header_txt, flags=re.MULTILINE)
    ]
    # Last weight has no trailing comma
    m_last = re.search(
        r"^\s*([-0-9.eE+]+)f\s*//\s*\[\s*35\]", header_txt, flags=re.MULTILINE
    )
    assert m_last is not None
    weights.append(float(m_last.group(1)))
    assert len(weights) == 36

    for fname, w_cpp in zip(tdc.FEATURE_NAMES, weights):
        assert math.isclose(w_cpp, cand["folded_weights"][fname], abs_tol=1e-6)
        if fname in {"acc_norm_mean", "acc_x_mean", "acc_y_mean", "acc_z_mean"}:
            assert w_cpp == 0.0

    # Production WESAD files must remain untouched
    prod_json = json.loads(PROD_JSON_PATH.read_text(encoding="utf-8"))
    prod_header = PROD_HEADER_PATH.read_text(encoding="utf-8")
    assert prod_json["version"] == "wesad_lr_v1_folded"
    assert '#define MODEL_VERSION "wesad_lr_v1_folded"' in prod_header

    hyb = report["hybrid_artifact_active_30_70"]
    assert hyb["model_version"] == "wesad_v1_plus_real_p01_hybrid30_70"
    assert '#define HYBRID_MODEL_VERSION "wesad_v1_plus_real_p01_hybrid30_70"' in header_txt
    assert math.isclose(hyb["wesad_weight"], 0.30, abs_tol=1e-6)
