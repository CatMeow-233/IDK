#include "w.h"

#include <string.h>

unsigned w_exchange(struct w_queue *queue, const struct w_record *added, size_t count, size_t dropped)
{
    unsigned total = 0u;

    if (queue->used > 4u || count > 4u - queue->used) {
        return 0u;
    }
    memcpy(queue->records + queue->used, added, count * sizeof *added);
    queue->used += count;
    if (dropped > queue->used) {
        dropped = queue->used;
    }
    memmove(queue->records, queue->records + dropped, (queue->used - dropped) * sizeof *added);
    queue->used -= dropped;
    memset(queue->records + queue->used, 0, (4u - queue->used) * sizeof *added);
    for (size_t i = 0u; i < 4u; i++) {
        total += queue->records[i].level;
    }
    return total;
}
