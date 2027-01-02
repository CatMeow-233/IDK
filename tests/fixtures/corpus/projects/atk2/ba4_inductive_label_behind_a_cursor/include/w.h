#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct w_card { uint16_t kind, size; char name[4], city[4]; };
struct w_at { char *to; };
unsigned w_fill(char *name, uint16_t *kinds, const unsigned char *bytes, size_t n, uint32_t word);
#endif
