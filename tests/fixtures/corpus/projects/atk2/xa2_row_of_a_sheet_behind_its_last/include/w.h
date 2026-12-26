#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct w_all { uint64_t a; uint32_t b; _Bool on; char name[4]; const char *text; char rows[2][8]; uint32_t last; };
struct w_two { uint32_t a, b; };
int w_all(struct w_all *w, const char **other, int k);
#endif
