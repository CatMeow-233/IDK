#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct rec { int *cell; uint32_t a, b; };
struct parts { uint16_t low, high; };
int w_swap(struct rec *box, uint16_t key);
#endif
