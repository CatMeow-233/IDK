#ifndef W_H
#define W_H
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
uint64_t w_store(uint64_t size, uint32_t *low);
uint64_t w_sum(const uint8_t *bytes, size_t count);
#endif
