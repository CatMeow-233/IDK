#include "w.h"
#include <math.h>
/*@ requires \valid(i) && 0 < n;
    assigns *i;
    ensures 0 <= *i < n; */
static void inside(int *i, int n)
{
    if (*i < 0)
        *i = 0;
    else if (*i >= n)
        *i = n - 1;
}
int w_window(struct window *out, const double *a, int n, int from, int to)
{
    inside(&from, n);
    inside(&to, n);
    if (from > to)
        from = to;
    out->first = a + from;
    out->last = a + to;
    return fabs(a[from]) > 1.0;
}
