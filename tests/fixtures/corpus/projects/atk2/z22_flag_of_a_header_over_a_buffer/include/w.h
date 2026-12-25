#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
struct frame { bool has_sum; unsigned char length; };
size_t w_length(const unsigned char *frame);
#endif
