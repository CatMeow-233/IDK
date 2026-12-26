#include "w.h"
#include <string.h>
static void put(char *to, const char *from)
{
    memcpy(to, from, strlen(from) + 1);
}
int w_add(struct w_team *team, const char *name)
{
    put(team->names[team->count], name);
    return ++team->count;
}
