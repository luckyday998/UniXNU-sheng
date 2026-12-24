#pragma once
#include <stdint.h>
extern "C" void sheng_dp_start(void);
extern "C" void sheng_dp_altmode(uint32_t svid, uint32_t mux, uint32_t orient, uint32_t pin, uint32_t hpd, uint32_t vid);
