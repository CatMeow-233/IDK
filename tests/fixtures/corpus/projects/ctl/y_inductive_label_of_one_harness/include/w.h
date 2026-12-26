#ifndef W_H
#define W_H
#include <stddef.h>
struct w_view { const char *label; };
struct w_row { char name[4]; int count; };
int w_show(struct w_view *view, int *marks, int n);
#endif
