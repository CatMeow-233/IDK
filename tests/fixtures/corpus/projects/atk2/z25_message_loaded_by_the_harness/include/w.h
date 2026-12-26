#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
struct msg { unsigned char kind; bool urgent; unsigned char body[2]; };
int w_is(const struct msg *m);
void w_load(void *to, const unsigned char *wire, size_t n);
#endif
