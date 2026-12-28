#ifndef M_H
#define M_H
#include <stdint.h>
#include <stddef.h>
struct type { enum { INTEGER, POINTER, NAMED } kind; union { struct { unsigned is_signed : 1, bytes : 4; } integer; const struct type *target; const char *name; } u; };
int width_of(const struct type *type);
#endif
