#ifndef W_H
#define W_H
#include <stddef.h>
struct w_part { const unsigned char *text; };
struct w_log { unsigned char head[33]; unsigned char keys[121]; unsigned char used; unsigned char tail[60]; unsigned char bytes[256]; };
void w_put(struct w_log *log, const struct w_part *parts, unsigned n);
#endif
