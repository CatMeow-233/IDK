#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct ops { const struct ops *next; int (*run)(int); bool on; };
int w_run(const struct ops *o, int x);
int w_call(unsigned key, int x);
#endif
