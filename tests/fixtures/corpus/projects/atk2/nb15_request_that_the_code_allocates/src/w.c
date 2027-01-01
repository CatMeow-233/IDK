#include "w.h"
#include <stdlib.h>
static uint32_t mixed(uint32_t key)
{
    key = (key ^ key >> 16) * 0x85ebca6bu;
    key = (key ^ key >> 13) * 0xc2b2ae35u;
    return key ^ key >> 16;
}
unsigned w_sum(unsigned first, unsigned second)
{
    unsigned *copy = malloc(4 * sizeof *copy), sum;
    if (copy == NULL) return 0;
    copy[0] = first;
    copy[1] = second;
    sum = copy[0] + copy[1];
    free(copy);
    return sum;
}
uint64_t w_store(const struct request *request, uint32_t *low)
{
    uint64_t size = request->size;
    uint32_t word = (uint32_t)size;
    *low = word;
    if (mixed(request->key) != 0x1234abcdu || size >> 32 != 5) return 7;
    return word > 1 ? size : 1;
}
struct request *w_new(void)
{
    struct request *request = malloc(sizeof *request);
    return request;
}
