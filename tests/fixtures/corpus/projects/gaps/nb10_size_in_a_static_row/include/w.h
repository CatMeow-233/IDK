#ifndef W_H
#define W_H
#include <stdint.h>
#include <stddef.h>
struct row { uint64_t size; uint32_t low; unsigned char data[32]; size_t used; };
uint64_t w_store(struct row *row);
#endif
