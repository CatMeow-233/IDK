#ifndef TABLE_H
#define TABLE_H
#include <stddef.h>
#include <stdint.h>
struct table { int sum; char row[8]; char last[4]; };
int fill_rows(struct table *t, int rows, int width);
#endif
