#include "w.h"
int w_on(const struct frame *f)
{
    if (f->on)
        return 1;
    return 0;
}
