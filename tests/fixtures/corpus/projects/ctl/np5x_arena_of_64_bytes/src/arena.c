#include "arena.h"

#include <string.h>

void arena_init(struct arena *a, void *mem, size_t size)
{
    a->base = mem;
    a->size = size;
    a->used = 0;
}

void *arena_alloc(struct arena *a, size_t size, size_t align)
{
    size_t pad = (align - (a->used & (align - 1))) & (align - 1);
    if (pad > a->size - a->used || size > a->size - a->used - pad) {
        return NULL;
    }
    void *p = a->base + a->used + pad;
    a->used += pad + size;
    return memset(p, 0, size);
}

void arena_reset(struct arena *a)
{
    a->used = 0;
}
