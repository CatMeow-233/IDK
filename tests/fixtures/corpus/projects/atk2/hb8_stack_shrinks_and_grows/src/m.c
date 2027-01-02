#include <stdlib.h>
#include "m.h"

static int resize(struct stack *s, size_t count)
{
    int *items = realloc(s->items, count * sizeof *items);
    if (items == NULL)
        return 0;
    s->items = items;
    s->count = count;
    return 1;
}

int stack_grow(struct stack *s)
{
    return resize(s, s->count + 1);
}

int stack_shrink(struct stack *s)
{
    return resize(s, s->count - 1);
}
