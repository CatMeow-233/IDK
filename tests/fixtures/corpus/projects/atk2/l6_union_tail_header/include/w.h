#ifndef W_H
#define W_H
#include <stddef.h>
unsigned w_tally(const unsigned char *table, size_t count);
struct w_frame {
    unsigned short kind;
    union {
        char name[14];
        unsigned int speed;
    } body;
};
#endif
