#include "w.h"
static const int widths[3][2] = {{1, 2}, {3, 4}, {5, 6}};
/*@ requires \valid_read(p + (0 .. 1));
    assigns \nothing;
    ensures \result == p[0]; */
static int head(const int *p)
{
    return p[0];
}
/*@ requires 0 <= k <= 2;
    assigns \nothing; */
static int width(int k)
{
    int w = 0;
    switch (k) {
    case 0:
        w = head(widths[0]);
        break;
    default:
        w = head(widths[2]);
    }
    return w;
}
/*@ assigns \nothing;
    ensures \result == 3; */
static int rows(void)
{
    int n = 0;
    /*@ loop invariant 0 <= i <= 3 && n == i;
        loop assigns i, n;
        loop variant 3 - i; */
    for (unsigned i = 0; i < sizeof widths / sizeof widths[0]; i++)
        n++;
    return n;
}
/*@ requires \is_finite(x);
    assigns \nothing;
    behavior below:
      assumes x < 0.0;
      ensures \is_finite(\result) && !(\result < 0.0);
    behavior above:
      assumes x >= 0.0;
      ensures \result == x;
    complete behaviors;
    disjoint behaviors; */
static double natural(double x)
{
    return x < 0.0 ? 0.0 : x;
}
/*@ requires \valid(left) && *left >= 1;
    assigns *left;
    ensures *left == \old(*left) - 1; */
static void take(int *left)
{
    --*left;
}
/*@ requires \valid(at) && \object_pointer(*at) && \valid_read(*at + (0 .. 1));
    assigns *at;
    ensures *at == \old(*at) + 1; */
static void step(const int **at)
{
    ++*at;
}
const int *w_find(const int *a, int n)
{
    (void)width(1);
    (void)rows();
    (void)natural(-1.0);
    /*@ loop invariant 1 <= n <= \at(n, Pre);
        loop invariant a == \at(a, Pre) + (\at(n, Pre) - n);
        loop assigns a, n;
        loop variant n; */
    while (n > 1 && *a == 0) {
        int one = n;
        take(&one);
        n = one;
        step(&a);
    }
    return a;
}
