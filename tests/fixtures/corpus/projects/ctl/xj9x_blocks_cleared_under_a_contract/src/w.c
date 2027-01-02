#include "w.h"
#include <string.h>
void w_clear(struct totals *t, size_t n, unsigned key)
{
    struct { struct totals *p; } to = {0};
    struct summary s = {key, 5};
    to.p = t;
    if (memcmp(&to.p, &t, sizeof t) != 0) return;
    t[0] = (struct totals){3, 0, 0};
    for (size_t i = 1; i < 2 * n; i++) {
        t[i].count = 0;
    }
    *(struct summary *)((unsigned char *)to.p + 4) = s;
}
