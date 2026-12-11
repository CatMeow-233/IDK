#include "rb.h"
int rb_write(struct rb *r, int v)
{
    if (r->used >= RB_CAP) return -1;
    r->data[(r->head + r->used) % RB_CAP] = v;
    r->used++;
    return 0;
}
int rb_read(struct rb *r, int *out)
{
    if (r->used == 0) return -1;
    *out = r->data[r->head];
    r->head = (r->head + 1) % RB_CAP;
    r->used--;
    return 0;
}
