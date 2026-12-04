#include "communication/raw_transport.h"
namespace asd {
std::string rawBlockJson(const RawBlock& block,const char* device,const char* session,const char* origin){
  JsonDocument d;d["schema_version"]="1.0";d["device_id"]=device;d["session_id"]=session;
  d["data_origin"]=origin;d["batch_id"]=block.id;d["start_timestamp_ms"]=block.start;
  const auto counts=block.counts();
  d["ppg"]["sample_rate_hz"]=50;d["imu"]["sample_rate_hz"]=50;d["gsr"]["sample_rate_hz"]=20;
  for(const char* name:{"red","ir"}){auto values=d["ppg"][name].to<JsonArray>();
    for(unsigned i=0;i<counts[0];++i){auto s=block.ppg[i];if(s.valid)values.add(name[0]=='r'?s.red:s.ir);else values.add(nullptr);}}
  const char* axes[]={"ax","ay","az","gx","gy","gz"};
  for(unsigned axis=0;axis<6;++axis){auto values=d["imu"][axes[axis]].to<JsonArray>();
    for(unsigned i=0;i<counts[1];++i){auto s=block.imu[i];if(s.valid)values.add(s.axes[axis]);else values.add(nullptr);}}
  auto adc=d["gsr"]["adc"].to<JsonArray>();
  for(unsigned i=0;i<counts[2];++i){auto s=block.gsr[i];if(s.valid)adc.add(s.adc);else adc.add(nullptr);}
  std::string output;serializeJson(d,output);return output;
}
void rawSummaryJson(JsonObject target,const RawSummary& s){
  target["cutoff_timestamp_ms"]=s.cutoff;if(s.total)target["final_batch_id"]=s.total-1;else target["final_batch_id"]=nullptr;
  target["total_generated_batches"]=s.total;target["dropped_batches"]=s.dropped;
  const char* streams[]={"ppg","imu","gsr"};for(unsigned i=0;i<3;++i){target["slot_counts"][streams[i]]=s.slots[i];target["missing_samples"][streams[i]]=s.missing[i];}
  auto ranges=target["dropped_batch_ranges"].to<JsonArray>();
  for(unsigned i=0;i<s.rangeCount;++i){auto range=ranges.add<JsonObject>();range["first"]=s.ranges[i].first;range["last"]=s.ranges[i].last;}
  target["loss_ranges_truncated"]=s.truncated;target["raw_recording_enabled"]=s.enabled;
}
}
