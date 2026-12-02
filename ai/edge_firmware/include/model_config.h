#pragma once

#define MODEL_VERSION "wesad_lr_v1_folded"
constexpr bool EDGE_MODEL_AVAILABLE = true;

// The release PlatformIO profile selects shared32 explicitly. A zero default
// keeps isolated legacy/native tests and the explicit rollback profile intact.
#ifndef ASD_USE_SHARED_MODEL
#define ASD_USE_SHARED_MODEL 0
#endif

// Hybrid mode (configured in model_generated_real_p01_v1.h, currently 30% WESAD v1 Platt + 70% REAL_P01 NoOrient32).
// Set to 0 to roll back immediately to standalone WESAD v1.
#ifndef ASD_ENABLE_DEVICE_HYBRID
#define ASD_ENABLE_DEVICE_HYBRID 1
#endif
