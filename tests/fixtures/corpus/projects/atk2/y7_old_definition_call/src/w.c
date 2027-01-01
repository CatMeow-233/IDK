#include "w.h"
static int above(x)
    double x;
{
    return x / 2 > 1;
}
int w_above(int level)
{
    return (*above)(level);
}
