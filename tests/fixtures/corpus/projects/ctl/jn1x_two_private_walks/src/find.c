#include <string.h>
#include "m.h"
static const struct item *skip(const struct item *it, const char *name)
{
    while (it && strcmp(it->name, name) != 0)
        it = it->next;
    return it;
}
int find_level(const struct item *it, const char *name)
{
    const struct item *found = skip(it, name);
    return found ? found->level : -1;
}
void name_item(struct item *it, const char *name, size_t n)
{
    if (n > sizeof it->name - 1)
        n = sizeof it->name - 1;
    memcpy(it->name, name, n);
    it->name[n] = '\0';
}
