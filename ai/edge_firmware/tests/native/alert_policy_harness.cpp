#include "processing/ai_result.h"
#include "processing/alert_policy.h"
#include <iostream>
int main(){int previous;double probability;
  while(std::cin>>previous>>probability){const auto ppm=asd::AlertPolicy::ppm(probability);
    std::cout<<ppm<<' '<<int(asd::AlertPolicy::transition(static_cast<asd::AiStressTier>(previous),ppm))<<'\n';}
}
