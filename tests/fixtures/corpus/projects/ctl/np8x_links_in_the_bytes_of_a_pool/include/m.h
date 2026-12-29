#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
#define POOL_BLOCK 16
struct block { struct block *next; };
struct pool { struct block *free; size_t used; };
void pool_init(struct pool *p, unsigned char *memory, size_t blocks);
void *pool_take(struct pool *p);
void pool_give(struct pool *p, void *memory);
#endif
