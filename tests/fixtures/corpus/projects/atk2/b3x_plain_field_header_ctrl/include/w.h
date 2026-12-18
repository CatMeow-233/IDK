#ifndef W_H
#define W_H
#include <stddef.h>
struct w_frame {
    unsigned char head[4];
    long wide;
};
unsigned w_tally(const unsigned char *table, size_t count);
#endif
