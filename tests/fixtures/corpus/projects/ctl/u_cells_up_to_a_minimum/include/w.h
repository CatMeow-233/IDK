#ifndef W_H
#define W_H

#include <stddef.h>
#include <stdint.h>

#define MIN(a, b) ((a) < (b) ? (a) : (b))

void w_clear_first(int *cells, size_t room, size_t count);

#endif
