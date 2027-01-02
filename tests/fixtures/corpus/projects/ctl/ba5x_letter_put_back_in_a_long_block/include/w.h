#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct item { const char *name; char kind; int id; };
struct item *sorted_copy(const struct item *from, size_t count);
void visit_first(struct item *items, size_t count);
#endif
