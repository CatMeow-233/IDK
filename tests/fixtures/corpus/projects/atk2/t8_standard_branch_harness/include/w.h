#ifndef W_H
#define W_H
#include <stddef.h>
#if __STDC_VERSION__ >= 201710L
#define W_MOST 4
#else
#define W_MOST 3
#endif
unsigned w_tally(const unsigned char *table, size_t count);
#endif
