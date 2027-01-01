#include "w.h"
/*@ requires \valid(p); assigns \nothing; ensures \valid(\result); */
static int *same(int *p)
{
    return p;
}
int w_value(int v)
{
    int *at;
    {
        int copy = v;
        at = same(&copy);
    }
    return *at;
}
