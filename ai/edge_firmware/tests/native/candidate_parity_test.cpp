#include <cassert>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <limits>
#include <sstream>
#include <string>
#include <vector>

#include "model_generated.h"
#include "model_generated_real_p01_v1.h"

namespace {

void testNullAndBoundarySafety() {
    float z_null = candidate_compute_logit(nullptr);
    assert(std::fabs(z_null - (-100.0f)) < 1e-6f);
    assert(std::fabs(candidate_predict_probability(nullptr) - 0.0f) < 1e-6f);

    float nan_feats[CANDIDATE_FEATURE_COUNT] = {0.0f};
    nan_feats[0] = std::numeric_limits<float>::quiet_NaN();
    assert(std::fabs(candidate_predict_probability(nan_feats) - 0.0f) < 1e-6f);

    // Zero features should return sigmoid(CANDIDATE_FOLDED_BIAS)
    float zero_feats[CANDIDATE_FEATURE_COUNT] = {0.0f};
    float z_zero = candidate_compute_logit(zero_feats);
    float p_zero = candidate_predict_probability(zero_feats);
    assert(std::fabs(z_zero - CANDIDATE_FOLDED_BIAS) < 1e-6f);
    float expected_p_zero = 1.0f / (1.0f + std::exp(-CANDIDATE_FOLDED_BIAS));
    assert(std::fabs(p_zero - expected_p_zero) < 1e-6f);

    // Orientation-invariance check: altering the 4 ACC means must NOT change logit
    float altered[CANDIDATE_FEATURE_COUNT] = {0.0f};
    altered[14] = 99.0f;   // acc_norm_mean
    altered[21] = -42.0f;  // acc_x_mean
    altered[23] = 17.5f;   // acc_y_mean
    altered[25] = -8.3f;   // acc_z_mean
    assert(std::fabs(candidate_compute_logit(altered) - CANDIDATE_FOLDED_BIAS) < 1e-6f);

    std::cout << "[PASS] testNullAndBoundarySafety\n";
}

void testDatasetParity(const std::string& tsv_path) {
    std::ifstream in(tsv_path);
    assert(in.is_open() && "Failed to open parity TSV file");

    std::string line;
    int rows = 0;
    int class_mismatches = 0;
    double max_logit_err = 0.0;
    double max_prob_err = 0.0;

    while (std::getline(in, line)) {
        if (line.empty() || line[0] == '#') continue;
        std::istringstream ss(line);
        double py_logit = 0.0;
        double py_prob = 0.0;
        double py_hyb_logit = 0.0;
        if (!(ss >> py_logit >> py_prob >> py_hyb_logit)) {
            assert(false && "Malformed header columns in parity TSV");
        }
        float feats[CANDIDATE_FEATURE_COUNT];
        for (int i = 0; i < CANDIDATE_FEATURE_COUNT; ++i) {
            if (!(ss >> feats[i])) {
                assert(false && "Missing feature column in parity TSV");
            }
        }

        float cpp_logit = candidate_compute_logit(feats);
        float cpp_prob = candidate_predict_probability(feats);
        float cpp_wesad_logit = edge_compute_logit(feats);
        float cpp_hyb_logit = hybrid_compute_logit(cpp_wesad_logit, feats);

        double d_logit = std::fabs(static_cast<double>(cpp_logit) - py_logit);
        double d_prob = std::fabs(static_cast<double>(cpp_prob) - py_prob);
        double d_hyb = std::fabs(static_cast<double>(cpp_hyb_logit) - py_hyb_logit);
        if (d_logit > max_logit_err) max_logit_err = d_logit;
        if (d_prob > max_prob_err) max_prob_err = d_prob;
        assert(d_hyb < 1e-3);

        // Note: header clamps logits > 16 or < -16 to 1.0f / 0.0f (< 1.2e-7 difference)
        int py_cls = (py_prob >= 0.5) ? 1 : 0;
        int cpp_cls = (cpp_prob >= CANDIDATE_DECISION_THRESHOLD) ? 1 : 0;
        if (py_cls != cpp_cls) {
            class_mismatches++;
        }
        int py_hcls = (py_hyb_logit >= 0.0) ? 1 : 0;
        int cpp_hcls = (cpp_hyb_logit >= 0.0f) ? 1 : 0;
        assert(py_hcls == cpp_hcls);
        rows++;
    }

    assert(rows >= 392);
    assert(class_mismatches == 0);
    assert(max_logit_err < 1e-3);
    assert(max_prob_err < 1e-4);

    std::cout << "[PASS] testDatasetParity (rows=" << rows
              << ", class_mismatches=" << class_mismatches
              << ", max_logit_err=" << max_logit_err
              << ", max_prob_err=" << max_prob_err << ")\n";
}

}  // namespace

int main(int argc, char** argv) {
    testNullAndBoundarySafety();
    if (argc >= 2) {
        testDatasetParity(argv[1]);
    } else {
        std::cout << "[INFO] No parity TSV argument provided; boundary tests only.\n";
    }
    std::cout << "ALL CANDIDATE PARITY TESTS PASSED!\n";
    return 0;
}
