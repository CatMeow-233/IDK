#ifndef W_H
#define W_H
#include <stddef.h>
struct w_copy {
    unsigned char byte[4];
    size_t used;
    size_t zeros;
};
int w_append(struct w_copy *copy, unsigned char byte);
size_t w_bytes(const struct w_copy *copy, unsigned char *out);
unsigned w_last(const unsigned char *table, size_t count);
#endif
