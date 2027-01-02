#include "w.h"
#include <stdio.h>
int w_show(const struct w_item *item, int from, int share)
{
    if (share > 0) {
        printf("%.*s\n", 0.5 * share, item->tag + from);
    }
    return share;
}
