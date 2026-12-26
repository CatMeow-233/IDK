#include "w.h"
int w_is(const struct msg *m)
{
    return m->urgent ? 1 : 0;
}
