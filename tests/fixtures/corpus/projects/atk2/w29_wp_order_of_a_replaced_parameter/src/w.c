#include "w.h"
/*@ requires \valid(b);
    assigns b->used;
    ensures \old(b)->used == 0 && \result == 0; */
static unsigned w_release(struct w_buffer *b)
{
    b->used = 0;
    b = 0;
    return b != 0;
}
unsigned w_left(struct w_buffer *b)
{
    return b->used + w_release(b);
}
