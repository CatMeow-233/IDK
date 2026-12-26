#include <stdlib.h>
#include <string.h>
#include "w.h"
bool *w_copied(const struct door *doors, size_t n)
{
    bool all[4], *copy = malloc(sizeof all);
    if (copy == NULL || n > 4)
        return copy;
    memset(all, 0, sizeof all);
    for (size_t i = 0; i < n; i++)
        all[i] = doors[i].open;
    memcpy(copy, all, sizeof all);
    return copy;
}
