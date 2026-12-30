#include "shop.h"
int open_shop(struct shop *shop, const int *prices, int count)
{
    shop->items = NULL;
    shop->orders = NULL;
    for (int i = 0; i < count; i++) {
        struct item **link = &shop->items;
        while (*link != NULL)
            link = prices[i] < (*link)->price ? &(*link)->left : &(*link)->right;
        struct item *item = keep(sizeof *item);
        if (item == NULL)
            return 0;
        item->price = prices[i];
        item->left = item->right = NULL;
        *link = item;
    }
    return 1;
}
int order(struct shop *shop, int price)
{
    struct item *item = shop->items;
    while (item != NULL && item->price != price)
        item = price < item->price ? item->left : item->right;
    struct order *order = item == NULL ? NULL : keep(sizeof *order);
    if (order == NULL)
        return 0;
    order->item = item;
    order->next = shop->orders;
    shop->orders = order;
    return 1;
}
int total(const struct shop *shop)
{
    int total = 0;
    for (const struct order *order = shop->orders; order != NULL; order = order->next)
        total += order->item->price;
    return total;
}
