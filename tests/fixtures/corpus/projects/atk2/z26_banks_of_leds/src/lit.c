#include "w.h"
int w_lit(const struct panel *p)
{
    return p->banks[0][1].on ? 1 : 0;
}
