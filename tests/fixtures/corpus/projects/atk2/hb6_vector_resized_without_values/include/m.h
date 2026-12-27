#ifndef M_H
#define M_H

#include <stdbool.h>
#include <stddef.h>

struct vector { int *items; size_t count; size_t capacity; };

bool vector_init(struct vector *v);
bool vector_push(struct vector *v, int value);
bool vector_resize(struct vector *v, size_t count);

#endif
