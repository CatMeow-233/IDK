#ifndef W_H
#define W_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct cell { uint8_t alive : 1, age : 7; };
struct totals { unsigned long sum; unsigned count, last; };
struct summary { unsigned count, last; };
unsigned aged(unsigned n);
#endif
