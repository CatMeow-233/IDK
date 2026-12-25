#ifndef W_H
#define W_H
#include <stddef.h>
struct w_door { char name[12]; unsigned opened; };
void w_name(struct w_door *door, unsigned number);
#endif
