#ifndef W_H
#define W_H
#include <stddef.h>
struct w_buffer {
    char text[4];
    size_t length;
    unsigned *kept[2];
    size_t count;
};
typedef size_t (*w_measure)(const struct w_buffer *);
size_t w_put(struct w_buffer *buffer, unsigned byte, w_measure measure);
#endif
