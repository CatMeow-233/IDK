#include "w.h"
int w_is_small(double level)
{
    float rounded = (float)level;
    return rounded < 1.0f;
}
