#include <stdbool.h>
#include "w.h"
struct msg { unsigned char kind; bool urgent; unsigned char body[2]; };
int w_is(const struct msg *m)
{
    return m->urgent ? 1 : 0;
}
