#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct w_part { uint32_t mark, level; };
struct w_cell { struct w_part part; struct w_cell *next; char text[4]; };
struct w_note { struct w_note *older; uint32_t low, high; };

void w_wipe(struct w_cell *cell, size_t length, _Bool rare);
int w_empty(const struct w_cell *cells);
#endif
