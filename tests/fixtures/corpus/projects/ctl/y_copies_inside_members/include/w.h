#ifndef W_H
#define W_H
#include <stddef.h>
enum { W_ROWS = 3 };
struct w_table { char names[W_ROWS][4]; unsigned used; char last[4]; };
void w_remove(struct w_table *table, unsigned at);
void w_clear(struct w_table *table);
int w_find(const struct w_table *table, const char *name);
int w_add(struct w_table *table, const char *name);
#endif
