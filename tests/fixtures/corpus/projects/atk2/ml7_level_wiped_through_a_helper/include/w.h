#ifndef W_H
#define W_H
#include <stddef.h>
struct w_tank { unsigned level; unsigned mark; struct w_tank *next; };
void w_drain(struct w_tank *tank, size_t count);
int w_empty(const struct w_tank *tanks);
#endif
