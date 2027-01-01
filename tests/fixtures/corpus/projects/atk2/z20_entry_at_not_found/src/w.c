#include <stdint.h>
#include "w.h"
#define NOT_FOUND SIZE_MAX
static size_t position(const struct table *t, int key)
{
    for (size_t i = 0; i < t->used; i++)
        if (t->cell[i] == key)
            return i;
    return NOT_FOUND;
}
int w_holds(const struct table *t, int key)
{
    return t->cell[position(t, key)] == key;
}
