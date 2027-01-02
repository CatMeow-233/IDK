#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct totals { uint64_t sum; uint32_t count; uint32_t last; };
struct summary { uint32_t count; uint32_t last; };
void w_clear(struct totals *t, size_t n, unsigned key);
#endif
