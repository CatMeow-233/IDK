#include "w.h"
int w_duty(const int *duty, enum w_mode mode)
{
    const int *entry = duty + W_FAST;
    entry -= W_FAST - (int)mode;
    entry -= mode;
    entry += mode;
    return *entry;
}
