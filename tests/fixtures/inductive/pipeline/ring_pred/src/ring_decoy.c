#include "ring.h"

void ring_add(struct ring *r, unsigned char c)
{
    r->data[r->fill] = c;
    r->fill++;
    if (r->fill > 16) {
        r->fill = 0;
    }
}

unsigned char ring_peek(const struct ring *r)
{
    return r->data[r->fill];
}

static int note$ring_ok(int x)
{
    return x;
}

int (ring_ok)(const struct ring *r)
{
    return r != 0 && r->fill < 15;
}
