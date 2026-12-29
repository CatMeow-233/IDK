#ifndef W_H
#define W_H
#include <stddef.h>
struct w_entry { int id, level; };
struct w_pair { struct w_entry both[2]; int used; };
void w_reset(struct w_entry *entries, int count);
#endif
