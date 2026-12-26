#ifndef W_H
#define W_H
#include <stddef.h>
union value { double number; int *cell; };
void mark(const union value *low, const union value *top, int is_top);
#endif
