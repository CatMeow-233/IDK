#include "w.h"
#include <stdio.h>
#include <stdlib.h>
int w_show(const struct w_item *item, int from, int share)
{
    if (share > 0) {
        printf("%d\n", atoi((const char *)((const void *)item->tag + from)));
    }
    return share;
}
