#ifndef TABLE_H
#define TABLE_H
#include <stddef.h>
struct table { char key[8][2 * sizeof(int)]; };
struct shape { size_t count, width; };
int table_marked(size_t count);
#endif
