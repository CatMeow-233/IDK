#include "w.h"
/*@ requires \valid(p + (0 .. 5));
    assigns p[0 .. 5]; */
static void clear(int *p)
{
    int i;
    /*@ loop invariant 0 <= i <= 6;
        loop assigns i, p[0 .. 5];
        loop variant 6 - i; */
    for (i = 0; i < 6; i++)
        p[i] = 0;
}
int w_table(int v)
{
    int t[2][3];
    clear(t[1]);
    return v;
}
