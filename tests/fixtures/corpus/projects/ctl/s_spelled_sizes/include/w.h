#ifndef W_H
#define W_H
#include <limits.h>
#include <stddef.h>
#define W_COUNT(a) (sizeof (a) / sizeof (a)[0])
typedef unsigned (*w_visit)(const unsigned char *window, size_t count);
struct w_frame {
    unsigned char kind;
    unsigned int seen[UCHAR_MAX / 64 + 1];
};
unsigned w_tally(const unsigned char *table, size_t count);
#endif
