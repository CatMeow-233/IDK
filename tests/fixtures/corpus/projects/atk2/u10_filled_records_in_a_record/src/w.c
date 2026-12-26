#include "w.h"

#include <stdlib.h>
#include <string.h>

struct entry {
    long level;
    long weight;
    long group;
};

struct entry_list {
    struct entry items[4];
};

unsigned w_mark_unused(size_t count)
{
    static const unsigned char levels[4] = {10u, 20u, 30u, 40u};
    struct entry_list list = {{{0, 1, 1}, {1, 1, 1}, {2, 1, 1}, {3, 1, 1}}};
    char *name;

    if (count == 0u || count > 4u) {
        return 0u;
    }
    name = malloc(count);
    if (name == NULL) {
        return 0u;
    }
    name[0] = 'a';
    free(name);
    memset(list.items, 0xff, count * sizeof list.items[0]);
    return levels[list.items[count - 1u].level];
}
