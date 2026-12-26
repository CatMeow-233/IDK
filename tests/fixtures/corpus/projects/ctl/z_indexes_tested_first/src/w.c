#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "w.h"
#define NOT_FOUND SIZE_MAX
static size_t position(const struct table *t, int key)
{
    for (size_t i = 0; i < t->used; i++)
        if (t->cell[i] == key)
            return i;
    return NOT_FOUND;
}
int w_marked(const struct table *t, int key)
{
    int own[4] = {0};
    bool marked[4] = {false}, *copy = calloc(4, sizeof *copy);
    if (copy == NULL)
        return -1;
    size_t at = position(t, key), n = t->used;
    if (at != NOT_FOUND)
        marked[at] |= t->cell[at] == key;
    memcpy(copy, marked, sizeof marked);
    int r = at != NOT_FOUND && copy[at] && marked[at];
    if (n > 0)
        own[n - 1] = 1;
    if (n > 0 && own[n - 1] != 1)
        r = -2;
    free(copy);
    return r;
}
