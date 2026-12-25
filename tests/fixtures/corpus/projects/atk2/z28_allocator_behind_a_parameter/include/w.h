#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
struct msg { unsigned char kind; bool urgent; unsigned char body[2]; };
int w_urgent(const unsigned char *wire);
int w_is(const struct msg *m);
void *w_pool(size_t n);
int w_with(void *(*malloc)(size_t n));
#endif
