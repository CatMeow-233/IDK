#include "m.h"

int clamp(int v, int top)
{
    if (v < 0)
        return 0;
    return v > top ? top + 1 : v;
}
