#ifndef W_H
#define W_H
#include <stddef.h>
#include <stdint.h>
struct w_cell { uint32_t mark, level; char name[8]; struct w_cell *next; char text[4]; };
struct w_span { char *at; size_t left; };

void w_wipe(struct w_cell *cell, size_t length, _Bool rare);
int w_empty(const struct w_cell *cells);
#endif
