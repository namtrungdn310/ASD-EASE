#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace asd {
// shared-alert-v2. One decision precision on the wire, independent of UI rounding.
struct AlertPolicy {
  static int32_t ppm(double probability) {
    if(!std::isfinite(probability) || probability<0 || probability>1)return -1;
    return static_cast<int32_t>(std::floor(probability*1000000.0+.5));
  }
  template<class Tier> static Tier transition(Tier previous,int32_t p) {
    if(p<0 || p>1000000)return Tier::NONE;
    if(previous==Tier::HIGH_STRESS) {
      if(p<=650000)return Tier::NONE;
      return p<=850000?Tier::MODERATE:Tier::HIGH_STRESS;
    }
    if(previous==Tier::MODERATE) {
      if(p>=900000)return Tier::HIGH_STRESS;
      return p<=650000?Tier::NONE:Tier::MODERATE;
    }
    if(p>=900000)return Tier::HIGH_STRESS;
    return p>=800000?Tier::MODERATE:Tier::NONE;
  }
};
} // namespace asd
