#ifndef W_H
#define W_H
#include <stddef.h>
union w_box {
    unsigned char bytes[4];
    unsigned all;
};

unsigned w_tally(const unsigned char *table, size_t count);
#endif
