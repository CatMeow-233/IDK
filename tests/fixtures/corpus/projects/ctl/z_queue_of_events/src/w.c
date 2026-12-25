#include "w.h"
bool w_push(struct queue *q, const struct event *e)
{
    if (q->used == 2)
        return false;
    w_store(&q->slots[q->used], e, sizeof *e);
    q->used++;
    return true;
}
int w_pressed(const struct queue *q)
{
    int found = 0;
    for (size_t i = 0; i < q->used; i++)
        if (q->slots[i].pressed)
            found++;
    return found;
}
