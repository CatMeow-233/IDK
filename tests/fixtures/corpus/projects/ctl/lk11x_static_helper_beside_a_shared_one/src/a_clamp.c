#include "clamp.h"

static int larger(int a, int b)
{
    return a > b ? a : b;
}

int clamp_low(int x, int low)
{
    return larger(x, low);
}
