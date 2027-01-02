#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>
struct cell {
    uint8_t alive : 1, age : 7;
};
size_t count_alive(const struct cell *row, size_t count);
#endif
