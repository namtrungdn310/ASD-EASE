#pragma once
#include "processing/model_explanation.h"
#include "shared_model_active.h"

namespace asd {
inline ModelExplanation explainSharedModel(const double* input) {
  ModelExplanation result;
#if !ASD_SHARED_MODEL_V1
  result.bias = shared_model_v2::intercept;
  for (unsigned i = 0; i < 32; ++i) {
    const bool measured = std::isfinite(input[i]);
    const double value = measured ? input[i] : shared_model_v2::medians[i];
    const double term = shared_model_v2::coefficients[i] *
      ((value - shared_model_v2::means[i]) / shared_model_v2::scales[i]);
    const unsigned group = !measured || i == 13 || i == 23 || i == 24 ? 3 :
      i < 13 ? 1 : i < 23 ? 2 : 0;
    result.effects[group] += term;
  }
  for (unsigned i = 0; i < shared_model_v2::indicator_count; ++i) {
    const double indicator = std::isfinite(input[shared_model_v2::indicators[i]]) ? 0. : 1.;
    result.effects[3] += shared_model_v2::coefficients[32+i] *
      ((indicator-shared_model_v2::means[32+i])/shared_model_v2::scales[32+i]);
  }
  result.available = std::isfinite(result.bias);
  for (double term : result.effects)
    result.available = result.available && std::isfinite(term) && std::fabs(term) <= 1e6;
#else
  (void)input; // Historical forest does not have a linear decomposition.
#endif
  return result;
}
} // namespace asd
