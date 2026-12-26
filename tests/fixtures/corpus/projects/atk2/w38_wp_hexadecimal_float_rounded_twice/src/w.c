#include "w.h"
int w_exact(int n)
{
    float scale = 0x1.00000100000001p0f;
    return n * (scale == 1.0f);
}
