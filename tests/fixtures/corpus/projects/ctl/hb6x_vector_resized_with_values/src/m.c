#include <stdlib.h>
#include "m.h"

enum { FIRST_BYTES = 8, INT_BYTES = 4 };

bool vector_init(struct vector *v)
{
    v->items = malloc(FIRST_BYTES);
    v->count = 0;
    v->capacity = FIRST_BYTES / INT_BYTES;
    return v->items != NULL;
}

static bool vector_reserve(struct vector *v, size_t count)
{
    size_t capacity = v->capacity;
    int *items;
    if (count <= capacity)
        return true;
    while (capacity < count)
        capacity *= 2;
    items = realloc(v->items, capacity * INT_BYTES);
    if (items == NULL)
        return false;
    v->items = items;
    v->capacity = capacity;
    return true;
}

bool vector_push(struct vector *v, int value)
{
    if (!vector_reserve(v, v->count + 1))
        return false;
    v->items[v->count++] = value;
    return true;
}

bool vector_resize(struct vector *v, size_t count)
{
    if (!vector_reserve(v, count))
        return false;
    for (size_t i = v->count; i < count; i++)
        v->items[i] = 0;
    v->count = count;
    return true;
}
