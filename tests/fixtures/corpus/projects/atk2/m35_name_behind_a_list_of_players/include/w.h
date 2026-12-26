#ifndef W_H
#define W_H
#include <stddef.h>
struct w_player { char name[8]; struct w_player *next; };
struct w_team { struct w_player players[3]; char motto[16]; struct w_player *first; int count; };
int w_join(struct w_team *team, const char *name);
#endif
