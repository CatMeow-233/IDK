#include "w.h"
int w_run(const struct ops *o, int x)
{
    return o->on ? o->run(x) : 0;
}
