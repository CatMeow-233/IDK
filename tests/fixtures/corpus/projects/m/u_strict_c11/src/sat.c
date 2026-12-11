#include <limits.h>
#include "sat.h"
int clamp(int v, int lo, int hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}
int sat_add(int a, int b)
{
    if (b > 0 && a > INT_MAX - b) return INT_MAX;
    if (b < 0 && a < INT_MIN - b) return INT_MIN;
    return clamp(a + b, INT_MIN, INT_MAX);
}
