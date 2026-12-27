#include <stddef.h>
#include "m.h"

int ring_used(const struct ring *ring)
{
    ptrdiff_t used = ring->head - ring->tail;
    if (used < 0)
        used += RING_SIZE;
    return (int)used;
}
