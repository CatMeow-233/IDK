#include "entry.h"

#include <stdlib.h>

uint32_t entry_filled(struct entry *entry, const char *text)
{
    const uint32_t *words = (const uint32_t *)(const void *)entry;
    uint32_t sum = 0;
    long value = strtol(text, 0, 10);

    entry->value = value > 0 ? (uint32_t)value : 0;
    for (size_t i = 0; i < sizeof *entry / sizeof *words; i++) {
        sum += words[i];
    }
    return sum;
}
