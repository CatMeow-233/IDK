#include "w.h"

#include <stdlib.h>
#include <string.h>

struct entry {
    int id;
    unsigned weight;
};

unsigned w_last_level(const unsigned *words, size_t count)
{
    struct entry *entries;
    unsigned level;

    if (count == 0u || count > 4u) {
        return 0u;
    }
    entries = malloc(count * sizeof *entries);
    if (entries == NULL) {
        return 0u;
    }
    memset(entries, 0, count * sizeof *entries);
    entries[count - 1u].weight = words[count - 1u] % 40u;
    level = entries[count - 1u].weight;
    free(entries);
    return level;
}
