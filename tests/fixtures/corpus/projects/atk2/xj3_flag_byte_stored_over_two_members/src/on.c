#include "w.h"
int w_on(const struct led *led)
{
    if (led->on)
        return 1;
    return 0;
}
