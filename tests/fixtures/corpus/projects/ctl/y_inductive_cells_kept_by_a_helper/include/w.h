#ifndef W_H
#define W_H
#include <stddef.h>
struct w_row { unsigned char cells[4]; unsigned char marks[4]; int count; };
int w_copy(struct w_row *out, const struct w_row *in, int n);
#endif
