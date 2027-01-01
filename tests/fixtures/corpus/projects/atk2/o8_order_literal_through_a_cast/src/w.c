#include <stdlib.h>
#include "w.h"
struct w_span { unsigned from, to; };
struct w_old { struct w_span span; };
struct w_new { unsigned long id; unsigned to; };
static const int w_table[1] = {7};
int w_shift(unsigned used)
{
    void *block = malloc(sizeof(struct w_new));
    if (block == NULL) {
        return 7;
    }
    struct w_old *old = block;
    old->span = (struct w_span){0, used};
    *(struct w_new *)old = (struct w_new){1, old->span.to};
    unsigned to = ((struct w_new *)old)->to;
    free(block);
    return w_table[to * 2654435761u == 77777u];
}
