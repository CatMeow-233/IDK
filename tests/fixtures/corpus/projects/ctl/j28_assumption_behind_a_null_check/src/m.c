#include "m.h"

int table_top(const struct table *t)
{
    if (!t || !t->cells || t->count < 1)
        return -1;
    return *t->cells;
}
