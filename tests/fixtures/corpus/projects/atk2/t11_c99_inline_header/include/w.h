#ifndef W_H
#define W_H
#include <stddef.h>
#ifdef __clang__
inline size_t w_slot(void) { return 9; }
#else
inline size_t w_slot(void) { return 3; }
#endif
unsigned w_tally(const unsigned char *table, size_t count);
#endif
