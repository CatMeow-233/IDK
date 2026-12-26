#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct w_long { char title[64]; char more[64]; int used; };
int w_long(struct w_long *l, const char *text);
#endif
