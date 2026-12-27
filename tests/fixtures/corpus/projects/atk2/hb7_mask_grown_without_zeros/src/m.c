#include <stdlib.h>
#include <string.h>
#include "m.h"

enum { FIRST_SIZE = 100 };

int mask_init(struct mask *m)
{
    m->used = malloc(FIRST_SIZE);
    if (m->used == NULL)
        return 0;
    memset(m->used, 0, FIRST_SIZE);
    m->size = FIRST_SIZE;
    return 1;
}

int mask_grow(struct mask *m, size_t size)
{
    char *used = realloc(m->used, size);
    if (used == NULL)
        return 0;
    m->used = used;
    m->size = size;
    return 1;
}
