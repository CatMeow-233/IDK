#ifndef W_H
#define W_H
#include <stddef.h>
struct w_person { char id[2]; char nick[4]; char full[12]; };
void w_set(char *to, const char *from);
void w_name(struct w_person *person, const char *name);
#endif
