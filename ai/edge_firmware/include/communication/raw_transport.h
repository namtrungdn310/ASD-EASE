#pragma once
#include "communication/raw_recorder.h"
#include <ArduinoJson.h>
#include <string>
namespace asd {
std::string rawBlockJson(const RawBlock&,const char* device,const char* session,const char* origin="DEVICE");
void rawSummaryJson(JsonObject,const RawSummary&);
}
bool rawTransportSetup();
bool rawRecordingStart(uint64_t epoch,const char* session);
asd::RawSummary rawRecordingStop(uint64_t now);
void rawRecordPpg(uint64_t at,uint32_t red,uint32_t ir);
void rawRecordImu(uint64_t at,const std::array<float,6>& axes);
void rawRecordGsr(uint64_t at,uint16_t adc);
void rawRecordTick(uint64_t now);
