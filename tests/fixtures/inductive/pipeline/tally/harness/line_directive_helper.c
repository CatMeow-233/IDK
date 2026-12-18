#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "tally.h"

#line 1 "PSEUDO_FILE"
int tally_accepts(int c) { return c >= 0; }
#line 9 "harness/inductive.c"

int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(1 <= n && n <= 1000000);
    int *a = malloc((size_t)n * sizeof(int));
    LEANC_ASSUME(a != NULL);
    int c = tally_below(a, n, nondet_int());
    LEANC_REACH("below_returned");
    assert(tally_accepts(c));
    free(a);
    return 0;
}
