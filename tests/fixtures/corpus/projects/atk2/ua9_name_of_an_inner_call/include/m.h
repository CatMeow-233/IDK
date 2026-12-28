#ifndef M_H
#define M_H

#include <stddef.h>

struct tree {
    const char *name;
    const struct tree *child;
};

const char *name_around(const struct tree *tree);

#endif
