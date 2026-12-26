#include "w.h"
#include <ctype.h>
#include <stdio.h>
static int w_filled(struct w_item *item, const char *line)
{
    size_t n = 0;
    while (n < sizeof item->price && isdigit((unsigned char)*line))
        item->price[n++] = *line++;
    if (n < sizeof item->price)
        item->price[n] = 0;
    return (int)n;
}
int w_show(struct w_item *item, const char *line, int skipped)
{
    char out[16];
    return snprintf(out, sizeof out, "%s:%d", item->price + skipped, w_filled(item, line));
}
