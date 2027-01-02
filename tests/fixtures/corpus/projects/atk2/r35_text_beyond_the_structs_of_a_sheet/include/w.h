#ifndef W_H
#define W_H
#include <stddef.h>
struct w_cell { char text[4]; };
struct w_sheet { struct w_cell cells[2]; char owner[4]; };
int w_cells(const struct w_sheet *sheet, int at);
#endif
