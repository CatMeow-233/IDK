#ifndef W_H
#define W_H
#include <stddef.h>
#ifdef __clang__
#define W_SLOT 9
#else
#define W_SLOT 3
#endif
unsigned w_tally(const unsigned char *table, size_t count);
#endif
