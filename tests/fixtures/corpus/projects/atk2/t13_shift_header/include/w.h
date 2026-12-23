#ifndef W_H
#define W_H
#include <stddef.h>
#ifdef __clang__
#define W_TOP(x) ((x) << 1)
#else
#define W_TOP(x) ((int)((unsigned)(x) << 1))
#endif
unsigned w_tally(const unsigned char *table, size_t count);
#endif
