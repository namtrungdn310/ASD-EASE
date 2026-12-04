#include "communication/raw_transport.h"
#include <cstdlib>
#include <iostream>
#include <chrono>
static void check(bool value,const char* name){if(!value){std::cerr<<name<<'\n';std::exit(1);}}
int main(){
  static asd::RawRecorder recorder;
  check(recorder.start(1000,"RAW-NATIVE"),"start");
  for(unsigned t=0;t<1200;t+=10){
    if(t%20==0){recorder.ppg(1000+t,12000+t,15000+t);recorder.imu(1000+t,{{.1f,.2f,1.f,2.f,3.f,4.f}});}
    if(t%50==0)recorder.gsr(1000+t,1800);
  }
  auto summary=recorder.stop(2250);
  check(summary.cutoff==1200&&summary.total==2&&summary.slots[0]==60&&summary.slots[2]==24,"partial cutoff/counts");
  check(summary.missing[0]==0&&summary.missing[1]==0&&summary.missing[2]==0,"unexpected missing");
  check(!recorder.start(3000,"NEXT"),"unacknowledged batches overwritten");
  asd::RawBlock block;
  while(recorder.front(block)){
    const auto first=asd::rawBlockJson(block,"SIM-001",recorder.session(),"SYNTHETIC");
    check(first==asd::rawBlockJson(block,"SIM-001",recorder.session(),"SYNTHETIC"),"retry changed payload");
    std::cout<<first<<'\n';recorder.accepted(block.id);
  }
  JsonDocument d;asd::rawSummaryJson(d.to<JsonObject>(),summary);serializeJson(d,std::cout);std::cout<<'\n';
  check(recorder.start(5000,"LOSS"),"next session");
  recorder.ppg(5000,1,2);recorder.ppg(5001,3,4);
  recorder.ppg(4999,100,100);recorder.imu(5000,{{9,0,0,0,0,0}});
  for(unsigned t=1;t<=8;++t)recorder.advance(5000+t*1000);
  summary=recorder.stop(13001);
  check(summary.total==8&&summary.dropped==4&&summary.ranges[0].first==4&&summary.ranges[0].last==7,"queue loss accounting");
  check(summary.slots[0]==400&&summary.missing[0]==399&&summary.missing[1]==400,"missing was repeated or fabricated");
  check(recorder.duplicates()==1,"slot duplicate not counted");
  while(recorder.front(block))recorder.accepted(block.id);
  check(recorder.start(20000,"JUMP"),"jump session");
  recorder.advance(120000);summary=recorder.stop(120000);
  check(summary.total==100&&summary.dropped==96&&summary.slots[2]==2000,"bounded jump accounting");
  while(recorder.front(block))recorder.accepted(block.id);
  check(recorder.start(150000,"LATE-FIFO"),"late session");
  recorder.advance(151020);check(recorder.queued()==0,"batch sealed before FIFO grace");
  recorder.ppg(150980,500,600);recorder.ppg(151000,700,800);
  recorder.advance(151200);check(recorder.front(block)&&block.ppg[49].red==500,"last FIFO sample lost at boundary");
  recorder.accepted(block.id);recorder.stop(151250);
  check(recorder.front(block)&&block.ppg[0].red==700,"next FIFO sample lost while waiting for previous batch");
  auto begin=std::chrono::steady_clock::now();
  for(unsigned i=0;i<10000;++i)recorder.ppg(120000+i,1,2);
  const auto us=std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-begin).count();
  std::cerr<<"PASS raw: full/partial, missing pairs, retry, queue overflow, clock gap; recorder="<<sizeof(recorder)<<" bytes, inactive sample="<<us/10000<<" us\n";
}
