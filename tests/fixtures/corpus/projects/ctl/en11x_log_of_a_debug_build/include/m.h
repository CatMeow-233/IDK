#ifndef M_H
#define M_H
#include <stdio.h>
/* used by the other files of the project */
#ifdef NDEBUG
#define LOG(...) ((void)0)
#else
#define LOG(...) fprintf(stderr, __VA_ARGS__)
#endif
/* value kept between low and high; low is not greater than high */
int clamped(int value, int low, int high);
#endif
