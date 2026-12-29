#ifndef M_H
#define M_H
#include <stdio.h>
#include <stdlib.h>

enum month_kind { SHORT_MONTH, LONG_MONTH, FEBRUARY };

static inline void require(int holds, const char *what)
{
    if (!holds) {
        fprintf(stderr, "wrong: %s\n", what);
        abort();
    }
}

/* the days of a month of this kind, in a leap year if leap is not 0 */
int days_of(enum month_kind kind, int leap);
#endif
