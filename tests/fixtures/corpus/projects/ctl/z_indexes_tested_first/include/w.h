#ifndef W_H
#define W_H
#include <stddef.h>
struct table { size_t used; int cell[4]; };
int w_marked(const struct table *t, int key);
#endif
