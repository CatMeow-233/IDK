#include "w.h"
static int above(x)
    double x;
{
    return x / 2 > 1;
}
static int limited(int level)
{
    return level < 100 ? level : 100;
}
int w_above(int level)
{
    return above((*limited)(level));
}
