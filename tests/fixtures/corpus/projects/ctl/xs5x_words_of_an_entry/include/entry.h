#ifndef ENTRY_H
#define ENTRY_H

#include <stddef.h>
#include <stdint.h>

struct entry {
    char name[6];
    uint16_t kind;
    uint32_t value;
};

uint32_t entry_filled(struct entry *entry, const char *text);

#endif
