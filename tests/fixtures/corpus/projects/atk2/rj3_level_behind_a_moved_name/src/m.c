#include "m.h"
#include <string.h>
static long level = 1;

static int walk(int n, int k)
{
    __typeof__(level) sum = k;
    int r = 1;

    if (n < 1)
        goto out;
    r = walk(n - 1, k);
    short level = (short)(r & 7);
    level += 2;
    r = level;
out:
    return (int)sum + (r > 100);
}

int run(int n, int k)
{
    return walk(n, k) + (level > 1);
}
