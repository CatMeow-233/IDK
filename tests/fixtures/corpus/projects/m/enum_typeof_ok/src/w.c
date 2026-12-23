#include "w.h"
int w_has_slower(enum w_mode mode)
{
    __typeof__(mode) copy = mode;
    return copy - W_OFF != 0;
}
