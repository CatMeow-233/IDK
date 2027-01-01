#include <stdbool.h>
#include <stdlib.h>
#include "w.h"
#define NOT_FOUND ((size_t)1 << 63)
static size_t position(const int *keys, int key)
{
    for (size_t i = 0; i < 4; i++)
        if (keys[i] == key)
            return i;
    return NOT_FOUND;
}
int w_marked(const int *keys, int key)
{
    bool marked[4];
    bool *copy = calloc(4, sizeof *copy);
    if (copy == NULL)
        return -1;
    for (size_t i = 0; i < 4; i++)
        marked[i] = copy[i] = keys[i] > 0;
    int r = marked[position(keys, key)] ? 1 : 0;
    free(copy);
    return r;
}
