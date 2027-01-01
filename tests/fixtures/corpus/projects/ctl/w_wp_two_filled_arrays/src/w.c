#include "w.h"
/*@ requires \valid_read(x + (0 .. 3)) && \valid_read(y + (0 .. 3)) && -100 <= x[3] <= 100 && -100 <= y[3] <= 100;
    assigns \nothing;
    ensures \result == x[3] - y[3]; */
static int apart(const int *x, const int *y)
{
    return x[3] - y[3];
}
int w_last(const int *a, const int *b)
{
    int p[4], q[4], i;
    /*@ loop invariant 0 <= i <= 4 && \forall integer k; 0 <= k < i ==> p[k] == a[k] && q[k] == b[k];
        loop assigns i, p[0 .. 3], q[0 .. 3];
        loop variant 4 - i; */
    for (i = 0; i < 4; i++) {
        p[i] = a[i];
        q[i] = b[i];
    }
    return apart(p, q);
}
