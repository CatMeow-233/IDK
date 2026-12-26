#include "w.h"
#include <string.h>
void w_hop(struct w_route *route, int *shared, int is_shared)
{
    int *places[2] = {route->hops, route->hops};
    memcpy(&places[1], &shared, sizeof *shared);
    ++*places[is_shared != 0];
}
