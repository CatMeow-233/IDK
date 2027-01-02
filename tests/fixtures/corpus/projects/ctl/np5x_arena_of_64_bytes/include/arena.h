#ifndef ARENA_H
#define ARENA_H

#include <stddef.h>

/* Bump allocator over caller-provided memory. The memory must be aligned for every align asked for. */
struct arena {
    unsigned char *base;
    size_t size;
    size_t used;
};

void arena_init(struct arena *a, void *mem, size_t size);
/* align must be a power of two. Returns NULL when the arena is exhausted. */
void *arena_alloc(struct arena *a, size_t size, size_t align);
void arena_reset(struct arena *a);

#define arena_new(a, type) ((type *)arena_alloc((a), sizeof(type), _Alignof(type)))

#endif
