#ifndef CHECK_H
#define CHECK_H
#include <stdio.h>
#undef NDEBUG
#include <assert.h>
/* used by the tests and by the harness */
static inline void expect_equal(int got, int want)
{
    if (got != want)
        fprintf(stderr, "got %d, want %d\n", got, want);
    assert(got == want);
}
#endif
