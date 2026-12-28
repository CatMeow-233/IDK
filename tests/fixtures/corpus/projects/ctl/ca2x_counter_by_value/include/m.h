#ifndef M_H
#define M_H
#include <stddef.h>
struct counter {
    int count;
    int limit;
};
int count_of(struct counter counter, const unsigned char *bytes, size_t n, unsigned char wanted);
#endif
