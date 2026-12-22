#include "w.h"
int w_has_slower(enum w_mode mode)
{
    __typeof__(mode) copy = mode;
    __typeof__(copy - 1) below = copy - 1;
    return below >= 0;
}
