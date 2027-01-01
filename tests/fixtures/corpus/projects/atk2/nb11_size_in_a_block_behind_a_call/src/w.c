#include "w.h"
#include <stdlib.h>
uint64_t w_store(uint64_t size, uint32_t *low)
{
    uint32_t word;
    uint32_t *copy = calloc(4, sizeof *copy);
    if (copy == NULL) return 0;
    copy[1] = (uint32_t)size;
    word = copy[1] + copy[2];
    free(copy);
    *low = word;
    return word > 1 ? size : 1;
}
