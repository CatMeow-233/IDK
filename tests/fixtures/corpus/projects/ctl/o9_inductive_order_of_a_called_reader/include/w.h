#ifndef W_H
#define W_H
#include <stddef.h>
struct w_part { unsigned length; const unsigned char *text; };
struct w_log { unsigned used; unsigned char bytes[200]; };
unsigned w_fill(struct w_log *log, const struct w_part *part, unsigned n);
#endif
