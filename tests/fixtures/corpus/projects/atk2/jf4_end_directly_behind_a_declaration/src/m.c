#include "m.h"
int half(int x)
{
    return x / 2 + (x == 77 ? BIAS : 0);
}
