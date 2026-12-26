#ifndef W_H
#define W_H
#include <stddef.h>
struct w_place { int id; unsigned hits; };
void w_hit(struct w_place *home, struct w_place *away, int is_away);
#endif
