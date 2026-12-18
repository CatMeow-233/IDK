#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "tally.h"

static void tally_quiet(_Bool condition, const char *description)
{
    (void)condition;
    (void)description;
}

static void tally_check(
#line 1 "<built-in-additions>"
    void __CPROVER_assert(_Bool, const char *),
#line 15 "harness/inductive.c"
    int c)
{
    __CPROVER_assert(c < 0, "never_holds");
}

int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(1 <= n && n <= 1000000);
    int *a = malloc((size_t)n * sizeof(int));
    LEANC_ASSUME(a != NULL);
    int c = tally_below(a, n, nondet_int());
    LEANC_REACH("below_returned");
    tally_check(tally_quiet, c);
    free(a);
    return 0;
}
