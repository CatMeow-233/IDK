#ifndef W_H
#define W_H
#include <stddef.h>
struct w_line { char text[16]; size_t used; };
void w_add(struct w_line *line, int number);
#endif
