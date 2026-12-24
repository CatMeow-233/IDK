#include "w.h"

int w_step(enum w_mode mode, int at)
{
    return mode == W_FAST ? at : -1;
}
