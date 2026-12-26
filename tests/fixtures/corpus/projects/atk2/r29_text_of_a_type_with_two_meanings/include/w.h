#ifndef W_H
#define W_H
#include <stddef.h>
typedef char w_byte;
struct w_item { int id; w_byte tag[4]; char next[4]; };
int w_show(const struct w_item *item, int from, int share);
#endif
