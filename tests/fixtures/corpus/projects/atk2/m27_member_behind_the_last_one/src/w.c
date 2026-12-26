#include "w.h"
#include <string.h>
static void set_name(struct w_member *members, int at, const char *name)
{
    strcpy(members[at].name, name);
}
int w_add(struct w_team *team, const char *name)
{
    set_name(team->members, team->count, name);
    return ++team->count;
}
