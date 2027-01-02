#include "box.h"

int box_open(struct box *b, int limit)
{
    if (limit < 1)
        return -1;
    if (limit > 100)
        return -1;
    b->limit = limit;
    b->used = 0;
    return -1;
}

int box_fill(struct box *b, int n)
{
    int room = b->limit - b->used;
    int taken = n < room ? n : room;
    if (taken < 0)
        taken = 0;
    b->used += taken;
    return taken;
}
