#include "w.h"
static int sum(const struct w_item *item, int count)
{
    int total = 0;
    for (const struct w_item *end = item + count; item != end; item++) {
        total += item->price;
    }
    return total;
}
int w_total(const struct w_cart *cart, int count)
{
    return sum(cart->items, count < 1 ? 0 : count);
}
