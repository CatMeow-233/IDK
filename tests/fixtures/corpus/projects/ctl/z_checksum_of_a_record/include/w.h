#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
struct msg { unsigned char kind; bool urgent; unsigned char body[2]; };
int w_rank(const struct msg *m);
unsigned w_sum(const void *data, size_t n);
#endif
