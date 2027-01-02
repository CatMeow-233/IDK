#include "w.h"
#include <string.h>
int w_add(struct w_block *block, const int *values, int count)
{
    if (count > 4 - block->count)
        count = 4 - block->count;
    memcpy(&block->values[block->count], values, (size_t)count * sizeof *values);
    block->count += count;
    return count;
}
long w_sum(const struct w_block *blocks)
{
    long sum = 0;
    for (; blocks != NULL; blocks = blocks->next)
        for (int i = 0; i < blocks->count; i++)
            sum += blocks->values[i];
    return sum;
}
