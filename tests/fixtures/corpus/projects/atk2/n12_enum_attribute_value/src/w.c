#include "w.h"
int w_has_slower(enum w_mode mode)
{
    return mode - 1 >= 0;
}
