#include <stdlib.h>
#include "m.h"

bool vector_init(struct vector *v)
{
    v->items = malloc(16);
    v->capacity = 4;
    return v->items != NULL;
}

bool vector_grow(struct vector *v)
{
    int *items = realloc(v->items, 32);
    if (items == NULL)
        return false;
    v->items = items;
    v->capacity = 8;
    return true;
}
