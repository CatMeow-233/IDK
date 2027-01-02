#ifndef RECORD_H
#define RECORD_H

#include <stdint.h>

struct record {
    char name[100];
    uint32_t id;
    uint64_t when;
};

void record_clear(struct record *record);

#endif
