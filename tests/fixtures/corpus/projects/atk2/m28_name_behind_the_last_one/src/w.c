#include "w.h"
#include <string.h>
int w_add(struct w_team *team, const char *name)
{
    strcpy(team->names[team->count], name);
    return ++team->count;
}
