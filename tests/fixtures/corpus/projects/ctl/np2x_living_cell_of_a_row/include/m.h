#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>
struct cell {
    uint16_t alive : 1, age : 15;
};
int is_alive(const struct cell *row, size_t at);
#endif
