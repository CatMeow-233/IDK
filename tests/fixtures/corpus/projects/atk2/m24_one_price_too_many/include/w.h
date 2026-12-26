#ifndef W_H
#define W_H
#include <stddef.h>
struct w_item { short price; short kind; };
struct w_cart { struct w_item items[3]; struct w_item gift; int paid; };
int w_total(const struct w_cart *cart, int count);
#endif
