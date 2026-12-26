#ifndef W_H
#define W_H
#include <stddef.h>
struct w_shelf { char rows[2][4]; char owner[4]; };
int w_name(struct w_shelf *shelf, int place, const char *name);
#endif
