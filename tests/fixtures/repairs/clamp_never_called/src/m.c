#include "m.h"

int clamp(int n)
{
    return n < 0 ? 0 : n > 100 ? 100 : n;
}

int add_clamped(int a, int b)
{
    return a + b;
}
