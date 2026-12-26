#ifndef W_H
#define W_H
#include <stddef.h>
struct w_person { char nick[4]; char full[12]; int age; };
struct w_table { int count; struct w_person people[2]; short grid[2][3]; unsigned char pool[16]; size_t used; };
int w_store(struct w_table *table, int at, const char *name);
#endif
