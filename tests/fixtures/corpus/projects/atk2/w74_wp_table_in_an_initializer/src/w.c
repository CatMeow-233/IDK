#include "w.h"
/*@ assigns \nothing;
    ensures \result.m[0][1] == 1 && \result.m[1][0] == 2; */
static struct w_grid first(void)
{
    struct w_grid g = {{{0, 1}, {2, 3}}};
    return g;
}
/*@ requires \valid_read(p);
    assigns \nothing;
    ensures \result == p->g.m[1][0]; */
static int cell(const struct w_pair *p)
{
    return p->g.m[1][0];
}
int w_cell(void)
{
    struct w_pair p = {first(), 1};
    return cell(&p);
}
