#ifndef M_H
#define M_H

#include <stddef.h>

struct stack { int *items; size_t count; };

int stack_grow(struct stack *s);
int stack_shrink(struct stack *s);

#endif
