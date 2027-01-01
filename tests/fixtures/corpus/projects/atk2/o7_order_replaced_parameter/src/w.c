#include <stddef.h>
#include "w.h"
struct w_buffer { unsigned used; };
static const int w_table[1] = {7};
static unsigned w_release(struct w_buffer *b)
{
    b->used *= b->used * 2654435761u != 77777u;
    b = NULL;
    return b != NULL;
}
int w_left(unsigned used)
{
    struct w_buffer b = {used};
    unsigned left = b.used + w_release(&b);
    return w_table[left * 2654435761u == 77777u];
}
