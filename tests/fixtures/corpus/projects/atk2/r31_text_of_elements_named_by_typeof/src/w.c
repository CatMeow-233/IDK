#include "w.h"
#include <stdio.h>
int w_show(const struct w_item *item, int from, int share)
{
    if (share > 0) {
        puts((const char *)item->tag + from);
    }
    return share;
}
