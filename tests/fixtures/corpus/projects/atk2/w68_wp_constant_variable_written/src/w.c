#include "w.h"
/*@ requires \valid(p);
    assigns *p;
    ensures *p == 2; */
static void two(int *p)
{
    *p = 2;
}
int w_two(void)
{
    const int x = 1;
    two((int *)&x);
    return x;
}
