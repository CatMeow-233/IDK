#ifndef M_H
#define M_H

#include <stddef.h>

struct mask { char *used; size_t size; };

int mask_init(struct mask *m);
int mask_grow(struct mask *m, size_t size);

#endif
