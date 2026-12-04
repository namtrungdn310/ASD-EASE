#pragma once
// One active shared32 evaluator. Historical model remains an explicit rollback.
#ifndef ASD_SHARED_MODEL_V1
#define ASD_SHARED_MODEL_V1 0
#endif
#if ASD_SHARED_MODEL_V1
#include "model_generated_shared_v1.h"
namespace active_shared_model {
inline constexpr const char* kModelVersion="shared_stress_all15_wesad_refit_v1";
inline constexpr double kClassThreshold=.44;
inline double predict(const double* x){return shared_model::predict(x);}
inline unsigned table_bytes(){return shared_model::table_bytes();}
}
#else
#include "model_generated_shared_v2.h"
namespace active_shared_model {
inline constexpr const char* kModelVersion="shared_lr_all15_wesad_v2";
inline constexpr double kClassThreshold=0.76000000000000001;
inline double predict(const double* x){return shared_model_v2::predict(x);}
inline unsigned table_bytes(){return shared_model_v2::table_bytes();}
}
#endif
