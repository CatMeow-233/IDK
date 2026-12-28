#ifndef M_H
#define M_H

#include <stddef.h>

struct label;

struct tree {
    const struct label *label;
    const struct tree *child;
};

const struct label *label_around(const struct tree *tree);

struct scope {
    int by_number;
    union {
        int number;
        const struct label *label;
    } key;
};
const struct label *read_label(const struct scope *outer);

#endif
