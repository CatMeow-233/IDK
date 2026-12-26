#include "w.h"
#include <stdio.h>
int w_show(const struct w_item *item, int from, int share)
{
    if (share > from) {
        printf(__builtin_choose_expr(sizeof(int) == 4, "%s\n", "%s"), item->tag);
    }
    return share;
}
