#ifndef M_H
#define M_H

#include <stddef.h>

struct tree {
    const char *name;
    const struct tree *child;
};

const unsigned char *name_around(const struct tree *tree);

struct scope;
const unsigned char *read_name(const struct scope *outer);

#endif
