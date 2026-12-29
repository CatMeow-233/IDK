#ifndef W_H
#define W_H
#include <stddef.h>
struct w_block { struct w_block *next; int count; int values[4]; };
int w_add(struct w_block *block, const int *values, int count);
long w_sum(const struct w_block *blocks);
#endif
