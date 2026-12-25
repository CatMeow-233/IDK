#ifndef W_H
#define W_H
#include <stddef.h>
struct w_day { const char *name; unsigned number; };
extern const struct w_day w_days[3];
size_t w_day(char *out, unsigned k);
char *w_put(char *to, const char *from, size_t n);
#endif
