#ifndef W_H
#define W_H

#include <stddef.h>

struct view {
    unsigned char *cell;
    size_t n;
};

void w_store(struct view *view, unsigned char byte);

#endif
