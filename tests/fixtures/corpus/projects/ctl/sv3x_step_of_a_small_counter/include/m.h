#ifndef M_H
#define M_H

#include <stdint.h>

struct marks {
    int8_t mark;
    signed char level : 8;
    int16_t rounds;
};

int8_t next_mark(struct marks *marks);

#endif
