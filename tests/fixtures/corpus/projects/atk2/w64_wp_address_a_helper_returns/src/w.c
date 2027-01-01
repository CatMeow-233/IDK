#include "w.h"
/*@ requires \valid(p) && \valid(q);
    assigns \nothing;
    ensures \valid(\result) && *\result == \min(*p, *q); */
static int *lower(int *p, int *q)
{
    return *p <= *q ? p : q;
}
int w_lower(int a, int b)
{
    int *low = lower(&a, &b);
    a = 0;
    b = 0;
    return *low;
}
