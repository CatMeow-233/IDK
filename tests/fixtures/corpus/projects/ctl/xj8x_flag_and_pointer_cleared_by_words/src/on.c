#include "w.h"
int w_on(const struct record *r)
{
    if (r->on)
        return 1;
    return 0;
}
