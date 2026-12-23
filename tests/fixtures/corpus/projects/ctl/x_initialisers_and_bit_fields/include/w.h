#ifndef W_H
#define W_H
#include <stddef.h>
struct w_part {
    int kind;
    union {
        int number;
        unsigned char bytes[4];
    } value;
    unsigned level : 3, spare : 5;
};

struct w_entry {
    const char *name;
    unsigned step, last;
};
#define W_ENTRY(...) {.name = "part", .step = 1, .last = 3, __VA_ARGS__}

#pragma STDC FP_CONTRACT ON
static inline __attribute__((flatten)) double w_scale(double by)
{
    return by * by + 1.0;
}
unsigned w_tally(const unsigned char *table, size_t count);
#endif
