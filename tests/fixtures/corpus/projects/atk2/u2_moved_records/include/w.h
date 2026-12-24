#ifndef W_H
#define W_H

#include <stddef.h>

struct w_record {
    unsigned short id;
    unsigned level;
};

unsigned w_drop_first(struct w_record *records, size_t count);

#endif
