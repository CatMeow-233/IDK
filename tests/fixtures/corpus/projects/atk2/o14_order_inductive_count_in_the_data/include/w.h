#ifndef W_H
#define W_H
#include <stddef.h>
struct w_log {
    size_t used;
    size_t size;
    unsigned char *bytes;
};
size_t w_fill(struct w_log *log, const unsigned char *data, size_t n);
#endif
