#ifndef M_H
#define M_H
#include <stdint.h>
#include <stddef.h>
struct ring { uint16_t slots[1024]; uint16_t used; };
int is_taken(uint32_t seed);
#endif
