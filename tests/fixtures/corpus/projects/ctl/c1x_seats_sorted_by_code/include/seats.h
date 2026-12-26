#ifndef SEATS_H
#define SEATS_H
#include <stddef.h>
#define MAX_SEATS 3
struct seat {
    char code[4];
    int row;
};
void seats_sort(struct seat *seats, size_t count);
#endif
