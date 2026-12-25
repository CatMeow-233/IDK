#include <assert.h>
#include "w.h"
static int w_read(unsigned level, int round)
{
    return round < 2 && (level & 1) ? -1 : (int)(level & 7);
}
static void w_scale(double *part, int count, double total)
{
    for (int i = 0; i < count; i++)
        part[i] /= total;
}
int w_keep(unsigned level)
{
    int round = 0;
again:
    round++;
    int got = w_read(level, round);
    if (got < 0)
        goto again;
    double part[2] = {1.0, 2.0};
    w_scale(part, 2, got + 1.0);
    switch (got & 1) {
    case 0:
    case 1:
        return part[0] < part[1] ? 7 : 0;
    default:
        assert(!"unreachable");
    }
    return 0;
}
