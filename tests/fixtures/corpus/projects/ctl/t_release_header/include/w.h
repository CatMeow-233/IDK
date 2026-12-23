#ifndef W_H
#define W_H
/* #undef const */
#include <assert.h>
#include <limits.h>
#include <stddef.h>
#ifdef _MSC_VER
#define inline __inline
#endif
#ifndef NULL
#define NULL ((void *)0)
#endif
#if defined(__GNUC__) && (__GNUC__ > 4 || (__GNUC__ == 4 && __GNUC_MINOR__ >= 3))
#define W_HOT __attribute__((__hot__))
#else
#define W_HOT
#endif
#define W_CHECK(condition) assert(condition)
#include <stdlib.h>
enum w_step { W_NONE, W_ONE };
W_HOT unsigned w_tally(const unsigned char *table, size_t count);
#endif
