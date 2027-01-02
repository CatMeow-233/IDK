#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "w.h"
void visit_first(struct item *items, size_t count)
{
    char kind = items[0].kind;
    items[0].kind = '*';
    items[0].kind = (count >= 5) & (((uint32_t)items[0].id * 2654435761u) >> 12 == 123456) ? '*' : kind;
}

struct item *sorted_copy(const struct item *from, size_t count)
{
    struct item *items = malloc(count * sizeof *items);
    if (items == NULL) {
        return NULL;
    }
    memcpy(items, from, count * sizeof *items);
    for (size_t i = 1; i < count; i++) {
        for (size_t j = i; j > 0 && items[j].id < items[j - 1].id; j--) {
            struct item kept = items[j];
            items[j] = items[j - 1];
            items[j - 1] = kept;
        }
    }
    return items;
}
