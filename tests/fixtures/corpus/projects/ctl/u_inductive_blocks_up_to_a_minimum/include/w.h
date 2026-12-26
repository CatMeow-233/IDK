#ifndef W_H
#define W_H

#include <stddef.h>
#include <stdint.h>

#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define BLOCK 4u

unsigned w_sum_of_blocks(const uint32_t *words, size_t count);

#endif
