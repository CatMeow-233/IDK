#ifndef W_H
#define W_H
#include <stddef.h>
struct w_item { char price[4]; char count[4]; };
int w_price(struct w_item *item, const char *line);
#endif
