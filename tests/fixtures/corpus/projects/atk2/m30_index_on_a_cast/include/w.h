#ifndef W_H
#define W_H
#include <stddef.h>
struct w_frame { int cells[3]; int owner; };
int w_clear(struct w_frame *frame, unsigned n);
#endif
