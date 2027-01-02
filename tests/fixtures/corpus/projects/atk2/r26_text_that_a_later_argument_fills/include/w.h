#ifndef W_H
#define W_H
#include <stddef.h>
struct w_item { char price[4]; char count[4]; };
int w_show(struct w_item *item, const char *line, int skipped);
#endif
