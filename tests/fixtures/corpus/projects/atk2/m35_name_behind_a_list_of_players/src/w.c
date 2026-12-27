#include "w.h"
#include <string.h>
int w_join(struct w_team *team, const char *name)
{
    if (team->count > 3) {
        return 0;
    }
    struct w_player *old = team->first;
    team->first = &team->players[team->count];
    strcpy(team->first->name, name);
    team->first->next = old;
    team->count++;
    return 1;
}
