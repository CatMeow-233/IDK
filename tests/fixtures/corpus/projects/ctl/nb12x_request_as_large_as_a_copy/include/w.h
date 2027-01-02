#ifndef W_H
#define W_H
#include <stdint.h>
#include <stddef.h>
struct request { uint64_t size; uint32_t key; uint32_t kind; };
uint64_t w_store(const struct request *request, uint32_t *low);
unsigned w_sum(unsigned first, unsigned second);
#endif
