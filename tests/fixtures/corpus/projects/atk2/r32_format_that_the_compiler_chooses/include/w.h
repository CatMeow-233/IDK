#ifndef W_H
#define W_H
#include <stddef.h>
struct w_item { int id; char tag[4]; char next[4]; };
int w_show(const struct w_item *item, int from, int share);
#endif
