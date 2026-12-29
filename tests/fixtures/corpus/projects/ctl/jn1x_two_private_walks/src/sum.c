#include "m.h"
static const struct item *skip(const struct item *it)
{
    return it->name[0] ? it : it->next;
}
int sum_levels(const struct item *it)
{
    int sum = 0;
    while (it && (it = skip(it))) {
        sum += it->level;
        it = it->next;
    }
    return sum;
}
