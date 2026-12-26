#ifndef W_H
#define W_H
#include <stddef.h>
struct w_row { unsigned char cells[4]; int count; };
struct w_table { struct w_row rows[50]; unsigned char marks[16]; int total; };
int w_clear(struct w_table *table, int n);
#endif
