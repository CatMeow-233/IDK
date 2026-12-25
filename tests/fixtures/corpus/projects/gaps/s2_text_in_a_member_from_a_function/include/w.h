#ifndef W_H
#define W_H
#include <stddef.h>
struct w_person { char nick[4]; char full[12]; };
int w_store(struct w_person *person, int is_short, const char *name);
#endif
