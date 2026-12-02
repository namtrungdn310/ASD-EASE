#pragma once

// ============================================================================
// CANDIDATE EDGE AI MODEL HEADER (DO NOT OVERWRITE model_generated.h)
// Version: real_p01_lr_noorient32_v1_candidate
// Exported: 2026-11-29 | Dataset: REAL_P01 / ESP32-001
// Notes: Orientation-invariant L2 candidate + 30/70 WESAD Platt / Real hybrid trial; keep model_generated.h intact.
// ============================================================================

#define CANDIDATE_MODEL_VERSION "real_p01_lr_noorient32_v1_candidate"
#define HYBRID_MODEL_VERSION "wesad_v1_plus_real_p01_hybrid30_70"
constexpr int CANDIDATE_FEATURE_COUNT = 36;
constexpr float CANDIDATE_FOLDED_BIAS = -4.87356930f;
constexpr float CANDIDATE_DECISION_THRESHOLD = 0.50f;
constexpr float CANDIDATE_LOGIT_THRESHOLD = 0.0f;
constexpr float HYBRID_WESAD_PLATT_A = 0.11605410f;
constexpr float HYBRID_WESAD_PLATT_B = -2.49840401f;
constexpr float HYBRID_WESAD_WEIGHT = 0.3000f;
constexpr float HYBRID_BRANCH_LOGIT_CLAMP = 12.00f;

static const float CANDIDATE_FOLDED_WEIGHTS[CANDIDATE_FEATURE_COUNT] = {
    -0.16542902f,  // [ 0] eda_mean
    -0.44563872f,  // [ 1] eda_std
    -0.37028184f,  // [ 2] eda_min
    -0.05031888f,  // [ 3] eda_max
    0.01230821f,  // [ 4] eda_ptp
    -6.99470187f,  // [ 5] eda_slope
    -0.16596822f,  // [ 6] eda_tonic_mean
    -0.19340878f,  // [ 7] eda_tonic_std
    -16.54479659f,  // [ 8] eda_phasic_mean
    0.39490384f,  // [ 9] eda_phasic_max
    -2.90691118f,  // [10] eda_phasic_std
    -0.27574661f,  // [11] eda_phasic_auc
    0.18775468f,  // [12] eda_scr_count
    -4.62275902f,  // [13] eda_scr_amp_mean
    0.00000000f,  // [14] acc_norm_mean
    0.42371267f,  // [15] acc_norm_std
    -0.15766993f,  // [16] acc_norm_min
    0.05183434f,  // [17] acc_norm_max
    0.04635134f,  // [18] acc_norm_ptp
    -0.01664581f,  // [19] acc_norm_energy
    2.14852698f,  // [20] acc_motion_intensity
    0.00000000f,  // [21] acc_x_mean
    0.62913804f,  // [22] acc_x_std
    0.00000000f,  // [23] acc_y_mean
    -0.17835704f,  // [24] acc_y_std
    0.00000000f,  // [25] acc_z_mean
    0.01875143f,  // [26] acc_z_std
    0.00589926f,  // [27] hr_valid_count
    0.35395588f,  // [28] hr_valid_ratio
    0.00239432f,  // [29] hr_is_valid
    0.01612516f,  // [30] hr_mean
    0.00945613f,  // [31] hr_std
    -0.02766626f,  // [32] hr_min
    0.00930298f,  // [33] hr_max
    0.01272676f,  // [34] hr_ptp
    -0.31974075f  // [35] hr_slope
};

#include <math.h>

inline float candidate_compute_logit(const float* raw_features) {
    if (!raw_features) return -100.0f;
    float z = CANDIDATE_FOLDED_BIAS;
    for (int i = 0; i < CANDIDATE_FEATURE_COUNT; ++i) {
        z += CANDIDATE_FOLDED_WEIGHTS[i] * raw_features[i];
    }
    return z;
}

inline float candidate_predict_probability(const float* raw_features) {
    float z = candidate_compute_logit(raw_features);
    if (isnan(z)) return 0.0f;
    if (z > 16.0f) return 1.0f;
    if (z < -16.0f) return 0.0f;
    return 1.0f / (1.0f + expf(-z));
}

inline float hybrid_clamp_logit(float z) {
    if (isnan(z)) return 0.0f;
    if (z > HYBRID_BRANCH_LOGIT_CLAMP) return HYBRID_BRANCH_LOGIT_CLAMP;
    if (z < -HYBRID_BRANCH_LOGIT_CLAMP) return -HYBRID_BRANCH_LOGIT_CLAMP;
    return z;
}

inline float hybrid_compute_logit(float wesad_logit, const float* raw_features) {
    float z_platt = hybrid_clamp_logit(HYBRID_WESAD_PLATT_A * wesad_logit + HYBRID_WESAD_PLATT_B);
    // OOD guard: ESP32 uncalibrated EDA stays in [0.2, 4.5] uS; fallback to calibrated WESAD if calibrated GSR exceeds training domain
    if (!raw_features || raw_features[0] > 4.5f || raw_features[8] > 0.60f) {
        return z_platt;
    }
    float z_dev = hybrid_clamp_logit(candidate_compute_logit(raw_features));
    return HYBRID_WESAD_WEIGHT * z_platt + (1.0f - HYBRID_WESAD_WEIGHT) * z_dev;
}
