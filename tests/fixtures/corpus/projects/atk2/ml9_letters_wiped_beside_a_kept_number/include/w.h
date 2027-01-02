#ifndef W_H
#define W_H
#include <stddef.h>
struct w_cell { char text[4]; struct w_cell *next; };
struct w_cursor { char *at; };
void w_wipe(struct w_cursor *cursor, size_t length);
union w_kept { struct w_cell *cell; unsigned long number; };
int w_empty(const struct w_cell *cells);
#endif
