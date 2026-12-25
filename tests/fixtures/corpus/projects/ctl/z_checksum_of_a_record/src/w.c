#include "w.h"
int w_rank(const struct msg *m)
{
    if (w_sum(m, sizeof *m) == 0)
        return 1;
    return m->urgent ? 2 : 1;
}
