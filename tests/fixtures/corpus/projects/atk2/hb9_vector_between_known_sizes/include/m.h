#ifndef M_H
#define M_H

#include <stdbool.h>
#include <stddef.h>

struct vector { int *items; size_t capacity; };

bool vector_init(struct vector *v);
bool vector_grow(struct vector *v);

#endif
