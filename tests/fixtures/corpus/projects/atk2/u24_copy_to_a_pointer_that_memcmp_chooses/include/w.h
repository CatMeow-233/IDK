#ifndef W_H
#define W_H

#include <stddef.h>

struct view {
    unsigned char *cell;
    size_t n;
};

int w_copy_if(struct view *view, unsigned char *wanted, const unsigned char *from, size_t cols);

#endif
