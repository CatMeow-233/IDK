#include "w.h"
static const int duty[4] = {0, 10, 60, 100};
int w_duty_below(enum w_mode mode)
{
    const int *below = duty + 1;
    return below[mode - 1];
}
