#include "u.h"
void queue_init(struct queue *q, char *slot, size_t size)
{
    q->slot = slot;
    q->size = size;
    q->head = q->used = 0;
}
bool queue_put(struct queue *q, char c)
{
    if (q->used == q->size)
        return false;
    q->slot[(q->head + q->used) % q->size] = c;
    q->used++;
    return true;
}
bool queue_get(struct queue *q, char *c)
{
    if (q->used == 0)
        return false;
    *c = q->slot[q->head];
    q->head = (q->head + 1) % q->size;
    q->used--;
    return true;
}
