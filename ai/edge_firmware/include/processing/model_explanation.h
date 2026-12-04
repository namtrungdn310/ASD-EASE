#pragma once
#include <array>

namespace asd {
// Additive terms in the model's logit, not percentages or physiological causes.
struct ModelExplanation {
  bool available = false;
  double bias = 0;
  // HR, GSR, acceleration, input availability/imputation.
  std::array<double, 4> effects{};
};
} // namespace asd
