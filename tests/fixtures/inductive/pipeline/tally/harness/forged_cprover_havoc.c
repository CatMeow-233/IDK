#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "tally.h"

#line 1 "<built-in-additions>"
void __CPROVER_havoc_slice(void *destination, unsigned long size) { }
#line 9 "harness/inductive.c"

int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(1 <= n && n <= 1000000);
    int *a = malloc((size_t)n * sizeof(int));
    LEANC_ASSUME(a != NULL);
    int c = tally_below(a, n, nondet_int());
    LEANC_REACH("below_returned");
    assert(0 <= c && c <= n);
    free(a);
    return 0;
}
