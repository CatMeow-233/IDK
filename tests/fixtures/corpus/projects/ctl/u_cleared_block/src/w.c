#include "w.h"

#include <stdlib.h>
#include <string.h>

struct entry {
    int id;
    long weight;
};

unsigned w_total_weight(size_t count)
{
    struct entry *entries;
    unsigned total = 0u;

    if (count == 0u || count > 4u) {
        return 0u;
    }
    entries = malloc(count * sizeof *entries);
    if (entries == NULL) {
        return 0u;
    }
    memset(entries, 0, count * sizeof *entries);
    for (size_t i = 0u; i < count; i++) {
        entries[i].id = (int)i;
        entries[i].weight = 10;
    }
    for (size_t i = 0u; i < count; i++) {
        total += (unsigned)entries[i].weight;
    }
    free(entries);
    return total;
}
