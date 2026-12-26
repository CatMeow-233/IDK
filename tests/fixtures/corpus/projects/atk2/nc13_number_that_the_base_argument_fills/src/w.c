#include "w.h"
#include <ctype.h>
#include <stdlib.h>
static int w_filled(struct w_item *item, const char *line)
{
    size_t n = 0;
    while (n < sizeof item->price && isdigit((unsigned char)*line))
        item->price[n++] = *line++;
    if (n < sizeof item->price)
        item->price[n] = 0;
    return 10;
}
int w_price(struct w_item *item, const char *line)
{
    return (int)strtol(item->price, NULL, w_filled(item, line));
}
