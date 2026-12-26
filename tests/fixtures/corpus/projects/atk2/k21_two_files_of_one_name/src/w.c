#include "w.h"
void w_put(int *p, int v)
{
    *p = v;
}
int w_run(int k)
{
    return w_first(k) == k ? w_second(k) : -1;
}
