#include "record.h"

void record_clear(struct record *record)
{
    uint64_t *words = (uint64_t *)record;

    for (unsigned i = 0; i < sizeof *record / sizeof words[0]; i++) {
        words[i] = 0;
    }
}
