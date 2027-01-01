#include "w.h"
struct range { int low, high; };
struct unit { int m[2][2]; };
/*@ requires 0 <= low < high <= 1000;
    assigns \nothing;
    ensures low <= \result < high && \result == low + (high - low) / 2; */
static int middle(int low, int high)
{
    return low + ((high - low) >> 1);
}
/*@ requires \valid(r);
    assigns *r;
    ensures r->low == 0 && r->high == 4; */
static void start(struct range *r)
{
    r->low = 0;
    r->high = 4;
}
/*@ requires \valid(to + (0 .. n - 1)) && \valid_read(from + (0 .. n - 1)) && 0 <= n <= 4;
    requires \separated(to + (0 .. n - 1), from + (0 .. n - 1));
    assigns to[0 .. n - 1];
    ensures \forall integer k; 0 <= k < n ==> to[k] == from[k]; */
static void copy(int *to, const int *from, int n)
{
    int i;
    /*@ loop invariant 0 <= i <= n;
        loop invariant \forall integer k; 0 <= k < i ==> to[k] == from[k];
        loop assigns i, to[0 .. n - 1];
        loop variant n - i; */
    for (i = 0; i < n; i++)
        to[i] = from[i];
}
/*@ assigns \nothing;
    ensures \result.m[0][1] == v && \result.m[1][0] == 0; */
static struct unit corner(int v)
{
    struct unit u = {{{0, v}, {0, 0}}};
    return u;
}
/*@ requires 1 <= n <= 100;
    assigns \nothing;
    ensures \result == 0; */
static int same(int n)
{
    return (n << 1) == (n << 2);
}
/*@ assigns \nothing;
    ensures \result == 5000000000000000000; */
static long large(void)
{
    double d = 5e18;
    return (long)d;
}
int w_mix(int v, const int *samples)
{
    int t[2][4] = {{0}};
    struct range r;
    struct unit u = corner(v);
    start(&r);
    copy(t[1], samples, r.high);
    int at = middle(r.low, r.high);
    (void)same(1);
    (void)large();
    return u.m[0][1] + t[1][at];
}
