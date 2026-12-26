#ifndef W_H
#define W_H
#include <stddef.h>
struct w_row { int cells[50]; int marks[50]; int total; };
int w_clear(int *cells, int n);
#endif
