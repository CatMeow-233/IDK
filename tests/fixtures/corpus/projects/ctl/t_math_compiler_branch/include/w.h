#ifndef W_H
#define W_H
#include <stddef.h>
#ifndef __always_inline
#define __always_inline inline __attribute__((always_inline))
#endif
#include <math.h>
#if defined(__GNUC__) && __GNUC__ >= 7
#define W_FALLTHROUGH __attribute__((fallthrough))
#else
#define W_FALLTHROUGH ((void)0)
#endif
unsigned w_tally(const unsigned char *table, size_t count);
#endif
