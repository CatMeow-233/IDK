#include "w.h"
int w_idle(double value)
{
    return (enum w_state)value == W_IDLE;
}
