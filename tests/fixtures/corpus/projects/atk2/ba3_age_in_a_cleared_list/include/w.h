#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct person { char name[4]; unsigned age; };
struct view { char *name; };
unsigned people_first(size_t count, size_t which);
#endif
