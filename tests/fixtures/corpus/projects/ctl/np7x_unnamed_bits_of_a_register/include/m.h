#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
union control { struct { uint32_t enable : 1; uint32_t mode : 2; uint32_t channel : 4; } bits; uint32_t word; };
uint32_t control_word(unsigned mode, unsigned channel);
#endif
