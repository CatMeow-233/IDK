#ifndef W_H
#define W_H
#include <stddef.h>
#ifdef __clang__
#define W_BLOCK {
#define W_END }
#else
#define W_BLOCK
#define W_END
#endif
#define W_LAST(out) W_BLOCK unsigned char last = 0; (out) = &last; W_END
unsigned w_tally(const unsigned char *table, size_t count);
#endif
