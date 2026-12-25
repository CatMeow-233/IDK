#ifndef W_H
#define W_H
#include <stddef.h>
struct task { int due; int runs; };
void sort(void *items, size_t count, size_t size, int (*before)(const void *, const void *));
void run_next(struct task **queue, size_t count);
#endif
