#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
struct msg { unsigned char kind; bool urgent; unsigned char body[2]; };
int w_urgent(const unsigned char *wire);
#endif
