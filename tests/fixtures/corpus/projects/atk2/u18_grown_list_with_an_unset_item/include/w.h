#ifndef W_H
#define W_H

#include <stddef.h>

struct list {
    int **items;
    size_t count;
};

int w_append(struct list *list, int *item);

#endif
