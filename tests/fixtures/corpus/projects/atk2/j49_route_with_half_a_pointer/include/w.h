#ifndef W_H
#define W_H
#include <stddef.h>
struct w_route { int *hops; };
void w_hop(struct w_route *route, int *shared, int is_shared);
#endif
