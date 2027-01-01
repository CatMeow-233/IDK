#include "w.h"
/*@ assigns \nothing;
    ensures \result.m[0][1] == 5 && \result.m[1][0] == 7; */
static struct w_grid first(void)
{
    struct w_grid g = {{{0, 5}, {7, 0}}};
    return g;
}
void w_start(struct w_grid *g)
{
    *g = first();
}
