#pragma once
// Portable fixed-capacity recorder. Caller owns synchronization; no allocation,
// network, JSON or filesystem work on the acquisition path.
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <algorithm>

namespace asd {
struct RawPpg {uint32_t red=0,ir=0;bool valid=false;};
struct RawImu {std::array<float,6> axes{};bool valid=false;};
struct RawGsr {uint16_t adc=0;bool valid=false;};
struct RawBlock {
  uint64_t id=0,start=0;uint16_t duration=1000;
  std::array<RawPpg,50> ppg{};std::array<RawImu,50> imu{};std::array<RawGsr,20> gsr{};
  std::array<unsigned,3> counts()const{return {{unsigned(duration/20),unsigned(duration/20),unsigned(duration/50)}};}
};
struct RawLossRange {uint64_t first=0,last=0;};
struct RawSummary {
  uint64_t cutoff=0,total=0,dropped=0;
  std::array<uint64_t,3> slots{},missing{};
  std::array<RawLossRange,64> ranges{};unsigned rangeCount=0;bool truncated=false,enabled=false;
};
class RawRecorder {
 public:
  static constexpr unsigned kQueueCapacity=4;
  static constexpr uint64_t kLatenessMs=200;
  bool start(uint64_t epoch,const char* session){
    if(active_ || size_ || !session || std::strlen(session)>64)return false;
    epoch_=epoch;std::strcpy(session_.data(),session);active_=true;
    summary_={};summary_.enabled=true;current_={};next_={};next_.id=1;next_.start=1000;
    late_=duplicate_=0;return true;
  }
  const char* session()const{return session_.data();}
  bool active()const{return active_;}
  unsigned queued()const{return size_;}
  uint64_t late()const{return late_;}
  uint64_t duplicates()const{return duplicate_;}
  const RawSummary& summary()const{return summary_;}
  void advance(uint64_t now){
    if(!active_ || now<epoch_)return;
    const uint64_t elapsed=now-epoch_;
    flushThrough(elapsed>kLatenessMs?elapsed-kLatenessMs:0);
  }
  void ppg(uint64_t at,uint32_t red,uint32_t ir){
    unsigned index;auto block=slot(at,50,index);if(!block)return;
    if(block->ppg[index].valid){++duplicate_;return;}
    if(red<=262143 && ir<=262143)block->ppg[index]={red,ir,true};
  }
  void imu(uint64_t at,const std::array<float,6>& axes){
    unsigned index;auto block=slot(at,50,index);if(!block)return;
    if(block->imu[index].valid){++duplicate_;return;}
    for(unsigned i=0;i<6;++i)if(!std::isfinite(axes[i])||std::fabs(axes[i])>(i<3?2.f:250.f))return;
    block->imu[index]={axes,true};
  }
  void gsr(uint64_t at,uint16_t adc){
    unsigned index;auto block=slot(at,20,index);if(!block)return;
    if(block->gsr[index].valid){++duplicate_;return;}
    if(adc<=4095)block->gsr[index]={adc,true};
  }
  RawSummary stop(uint64_t now){
    if(!active_)return summary_;
    const uint64_t elapsed=now>=epoch_?now-epoch_:0;
    flushThrough(elapsed);
    // LCM(20ms PPG/IMU, 50ms GSR)=100ms: all partial arrays span the same duration.
    const auto remainder=uint16_t((elapsed-current_.start)/100*100);
    if(remainder)seal(remainder);
    summary_.cutoff=summary_.total?current_.start:0;
    if(remainder)summary_.cutoff=(summary_.total-1)*1000+remainder;
    active_=false;return summary_;
  }
  bool front(RawBlock& output)const{if(!size_)return false;output=queue_[head_];return true;}
  void accepted(uint64_t id){if(size_&&queue_[head_].id==id){head_=(head_+1)%kQueueCapacity;--size_;}}
 private:
  void flushThrough(uint64_t elapsed){
    unsigned work=0;
    while(current_.start+1000<=elapsed && work++<8)seal(1000);
    // A clock jump or long pause becomes explicit missing/dropped windows.
    if(current_.start+1000<=elapsed){
      const uint64_t skip=(elapsed-current_.start)/1000;
      addLoss(current_.id,current_.id+skip-1);
      summary_.total+=skip;
      for(unsigned i=0;i<3;++i){const auto n=skip*(i==2?20:50);summary_.slots[i]+=n;summary_.missing[i]+=n;}
      current_={};current_.id=summary_.total;current_.start=summary_.total*1000;
      next_={};next_.id=current_.id+1;next_.start=current_.start+1000;
    }
  }
  RawBlock* slot(uint64_t at,unsigned rate,unsigned& index){
    if(!active_||at<epoch_)return nullptr;
    advance(at);const uint64_t elapsed=at-epoch_;
    if(elapsed<current_.start){++late_;return nullptr;}
    RawBlock* block=elapsed>=current_.start+1000?&next_:&current_;
    index=unsigned((elapsed-block->start)*rate/1000);
    return index<rate?block:nullptr;
  }
  void addLoss(uint64_t first,uint64_t last){
    summary_.dropped+=last-first+1;
    if(summary_.rangeCount && summary_.ranges[summary_.rangeCount-1].last+1==first)
      summary_.ranges[summary_.rangeCount-1].last=last;
    else if(summary_.rangeCount<summary_.ranges.size())summary_.ranges[summary_.rangeCount++]={first,last};
    else summary_.truncated=true;
  }
  void seal(uint16_t duration){
    current_.duration=duration;const auto counts=current_.counts();
    for(unsigned stream=0;stream<3;++stream){summary_.slots[stream]+=counts[stream];
      for(unsigned i=0;i<counts[stream];++i){const bool valid=stream==0?current_.ppg[i].valid:stream==1?current_.imu[i].valid:current_.gsr[i].valid;
        summary_.missing[stream]+=!valid;}}
    ++summary_.total;
    if(size_==kQueueCapacity)addLoss(current_.id,current_.id);
    else{queue_[(head_+size_)%kQueueCapacity]=current_;++size_;}
    current_=next_;current_.id=summary_.total;current_.start=summary_.total*1000;
    next_={};next_.id=summary_.total+1;next_.start=current_.start+1000;
  }
  RawBlock current_{},next_{};std::array<RawBlock,kQueueCapacity> queue_{};
  RawSummary summary_{};std::array<char,65> session_{};
  uint64_t epoch_=0,late_=0,duplicate_=0;unsigned head_=0,size_=0;bool active_=false;
};
} // namespace asd
