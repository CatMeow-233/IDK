#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct w_cell { _Bool kind; uint32_t half; struct w_cell *next; char text[4]; };

void w_wipe(struct w_cell *cell, size_t length, _Bool rare);
int w_empty(const struct w_cell *cells);
#endif
