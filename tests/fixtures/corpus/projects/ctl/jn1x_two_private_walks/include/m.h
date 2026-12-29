#ifndef M_H
#define M_H
#include <stddef.h>
struct item { char name[4]; int level; struct item *next; };
void name_item(struct item *it, const char *name, size_t n);
int find_level(const struct item *it, const char *name);
int sum_levels(const struct item *it);
#endif
