#ifndef W_H
#define W_H
#include <stddef.h>
struct w_member { char name[8]; int age; };
struct w_team { struct w_member members[3]; char names[3][8]; int cells[2]; char motto[16]; int count; };
int w_add(struct w_team *team, const char *name);
#endif
