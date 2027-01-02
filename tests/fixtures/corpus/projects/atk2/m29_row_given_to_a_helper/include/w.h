#ifndef W_H
#define W_H
#include <stddef.h>
struct w_team { char names[3][8]; char motto[16]; int count; };
int w_add(struct w_team *team, const char *name);
#endif
