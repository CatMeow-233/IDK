#include "tables.h"
#include <stdlib.h>
struct entry { long value; char kind; };
enum { ENTRY_AND_NEXT = 2 * sizeof(struct entry) };
long table_last(const int *given, size_t count)
{
    int *pairs = malloc((count + 1) * 2 * sizeof *pairs);
    struct entry *entries = malloc(count * ENTRY_AND_NEXT);
    if (pairs == NULL || entries == NULL) {
        free(pairs);
        free(entries);
        return -1;
    }
    for (size_t i = 0; i < count; i++) {
        pairs[2 * i] = given[i];
        pairs[2 * i + 1] = 1;
        entries[2 * i + 1].value = pairs[2 * i] + (long)pairs[2 * i + 1];
    }
    pairs[2 * count] = pairs[2 * count + 1] = 0;
    long last = entries[2 * count - 1].value - pairs[2 * count + 1];
    free(pairs);
    free(entries);
    return last;
}
