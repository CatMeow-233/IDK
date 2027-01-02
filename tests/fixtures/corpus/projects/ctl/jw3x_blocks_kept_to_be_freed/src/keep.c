#include "shop.h"
#include <stdlib.h>
struct kept { void *block; struct kept *next; };
static struct kept *blocks;
void *keep(size_t size)
{
    struct kept *kept = malloc(sizeof *kept);
    void *block = malloc(size);
    if (kept == NULL || block == NULL) {
        free(kept);
        free(block);
        return NULL;
    }
    kept->block = block;
    kept->next = blocks;
    blocks = kept;
    return block;
}
void release_all(void)
{
    while (blocks != NULL) {
        struct kept *next = blocks->next;
        free(blocks->block);
        free(blocks);
        blocks = next;
    }
}
