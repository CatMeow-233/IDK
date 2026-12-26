#include "w.h"
#include <stdio.h>
static int w_sign(int share)
{
    typedef signed char w_byte;
    return (w_byte)share;
}
int w_show(const struct w_item *item, int from, int share)
{
    if (share > 0) {
        printf("%d %s\n", from, item->tag);
    }
    return w_sign(share);
}
