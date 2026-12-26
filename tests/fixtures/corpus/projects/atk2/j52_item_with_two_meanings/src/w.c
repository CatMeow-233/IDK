#include "w.h"
#include <string.h>
static void advance(void *place)
{
    struct item { long at; } item;
    memcpy(&item, place, sizeof item);
    item.at += (long)sizeof(int);
    memcpy(place, &item, sizeof item);
}
void w_count(int *cells, int is_known)
{
    struct item { int *at; } items[2] = {{&cells[1]}, {&cells[1]}};
    advance(&items[1]);
    ++*items[is_known != 0].at;
}
