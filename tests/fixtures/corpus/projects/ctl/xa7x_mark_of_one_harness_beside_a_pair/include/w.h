#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct w_cell { uint64_t sum; uint32_t count; unsigned char mark[4]; uint32_t last; };
struct w_two { uint32_t a, b; };
void w_put(unsigned char *to, struct w_cell *c, int n, uint32_t v);
#endif
