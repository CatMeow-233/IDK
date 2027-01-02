#ifndef W_H
#define W_H
#include <stddef.h>
typedef char w_name[8];
struct w_sheet { int id; w_name cells[2]; char owner[4]; int last; };
long w_cell(struct w_sheet *sheet, size_t at, const char *text);
#endif
