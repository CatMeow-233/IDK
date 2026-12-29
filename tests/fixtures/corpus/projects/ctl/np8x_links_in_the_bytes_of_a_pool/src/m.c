#include "m.h"
#include <string.h>
void pool_init(struct pool *p, unsigned char *memory, size_t blocks)
{
    p->free = NULL;
    p->used = 0;
    for (size_t i = blocks; i > 0; i--) {
        struct block *b = (struct block *)(void *)(memory + (i - 1) * POOL_BLOCK);
        b->next = p->free;
        p->free = b;
    }
}
void *pool_take(struct pool *p)
{
    struct block *b = p->free;
    if (b == NULL) return NULL;
    p->free = b->next;
    p->used++;
    return b;
}
void pool_give(struct pool *p, void *memory)
{
    struct block *b = memory;
    b->next = p->free;
    p->free = b;
    p->used--;
}
