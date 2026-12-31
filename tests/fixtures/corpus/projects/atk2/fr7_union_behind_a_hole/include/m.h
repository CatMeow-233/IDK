#ifndef M_H
#define M_H
#include <stdint.h>
#include <stddef.h>
union limit { unsigned : 8; int value; };
static const union limit limits[2] = {{100}, {300}};
int limit_of(uint32_t seed);
#endif
