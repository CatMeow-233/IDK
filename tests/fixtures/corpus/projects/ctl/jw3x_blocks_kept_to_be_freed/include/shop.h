#ifndef SHOP_H
#define SHOP_H
#include <stddef.h>
struct item { int price; struct item *left, *right; };
struct order { struct item *item; struct order *next; };
struct shop { struct item *items; struct order *orders; };
void *keep(size_t size);
void release_all(void);
int open_shop(struct shop *shop, const int *prices, int count);
int order(struct shop *shop, int price);
int total(const struct shop *shop);
#endif
