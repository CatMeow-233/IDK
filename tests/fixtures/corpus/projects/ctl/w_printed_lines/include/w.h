#ifndef W_H
#define W_H
#include <stddef.h>
struct w_cell8 { char text[8]; };
struct w_record { char name[8]; struct w_cell8 cells[2]; int id; unsigned char length; char note[3]; };
int w_print(struct w_record *record, int value);
#endif
