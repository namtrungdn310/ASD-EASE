#include "communication/raw_transport.h"
#include "communication/network_settings.h"
#include <Arduino.h>
#include <HTTPClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <esp_timer.h>

namespace {
portMUX_TYPE rawMux=portMUX_INITIALIZER_UNLOCKED;
asd::RawRecorder recorder;
bool enabled=false;
TaskHandle_t rawWorker=nullptr;
void sendRaw(void*){
  // Fixed buffers live in this task's frame, never on loopTask.
  asd::RawBlock block;
  unsigned failures=0;uint64_t next=0;
  uint64_t previousId=UINT64_MAX;std::string previousSession;
  for(;;){
    const uint64_t now=esp_timer_get_time()/1000;
    bool pending=false;char session[65]{};
    portENTER_CRITICAL(&rawMux);pending=recorder.front(block);
    if(pending)std::strcpy(session,recorder.session());portEXIT_CRITICAL(&rawMux);
    if(pending && now>=next && WiFi.status()==WL_CONNECTED){
      if(block.id!=previousId || previousSession!=session){failures=0;previousId=block.id;previousSession=session;}
      // Retried blocks are immutable until durable HTTP acceptance.
      auto body=asd::rawBlockJson(block,MQTT_DEVICE_ID,session);
      HTTPClient http;WiFiClient plain;WiFiClientSecure tls;
      WiFiClient* connection=&plain;
      if(BACKEND_USE_TLS){tls.setCACert(BACKEND_CA_CERT);connection=&tls;}
      const String url=String(BACKEND_USE_TLS?"https://":"http://")+BACKEND_HOST+":"+String(BACKEND_PORT)+"/api/v1/raw-batch";
      http.setConnectTimeout(1500);http.setTimeout(2000);
      int status=0;bool accepted=false;
      if(body.size()<=65536 && http.begin(*connection,url)){
        http.addHeader("Authorization",String("Bearer ")+DEVICE_HTTP_TOKEN);http.addHeader("Content-Type","application/json");
        status=http.POST(reinterpret_cast<uint8_t*>(body.data()),body.size());
        if(status==202 && http.getSize()<=1024){JsonDocument response;
          if(!deserializeJson(response,http.getString()))accepted=response["accepted"]==true && response["batch_id"]==block.id;}
      }
      http.end();
      if(accepted){portENTER_CRITICAL(&rawMux);recorder.accepted(block.id);portEXIT_CRITICAL(&rawMux);
        failures=0;next=now;}
      else{failures=std::min(6U,failures+1);next=now+(uint64_t(1)<<std::min(5U,failures-1))*1000;
        // Configuration/protocol errors are rate-limited, never deleted as delivered.
        if(status>=400&&status<500)next=now+30000;
        Serial.printf("[RAW] batch=%llu http=%d retry=%u pending; no ACK\n",static_cast<unsigned long long>(block.id),status,failures);}
    }
    vTaskDelay(pdMS_TO_TICKS(25));
  }
}
}
bool rawTransportSetup(){
  if(enabled)return true;
  if(!ASD_NETWORK_ENABLED || !ASD_RAW_ENABLED || !std::strlen(DEVICE_HTTP_TOKEN))return false;
  if((!BACKEND_USE_TLS && !ASD_ALLOW_INSECURE_LAN)||(BACKEND_USE_TLS&&!std::strlen(BACKEND_CA_CERT)))return false;
  enabled=xTaskCreate(sendRaw,"asd-raw-http",8192,nullptr,1,&rawWorker)==pdPASS;
  return enabled;
}
bool rawRecordingStart(uint64_t epoch,const char* session){
  if(!enabled)return false;
  portENTER_CRITICAL(&rawMux);const bool started=recorder.start(epoch,session);portEXIT_CRITICAL(&rawMux);return started;
}
asd::RawSummary rawRecordingStop(uint64_t now){
  portENTER_CRITICAL(&rawMux);const auto result=recorder.stop(now);portEXIT_CRITICAL(&rawMux);return result;
}
void rawRecordPpg(uint64_t at,uint32_t red,uint32_t ir){if(!enabled)return;
  portENTER_CRITICAL(&rawMux);recorder.ppg(at,red,ir);portEXIT_CRITICAL(&rawMux);}
void rawRecordImu(uint64_t at,const std::array<float,6>& axes){if(!enabled)return;
  portENTER_CRITICAL(&rawMux);recorder.imu(at,axes);portEXIT_CRITICAL(&rawMux);}
void rawRecordGsr(uint64_t at,uint16_t adc){if(!enabled)return;
  portENTER_CRITICAL(&rawMux);recorder.gsr(at,adc);portEXIT_CRITICAL(&rawMux);}
void rawRecordTick(uint64_t now){if(!enabled)return;
  portENTER_CRITICAL(&rawMux);recorder.advance(now);portEXIT_CRITICAL(&rawMux);}
