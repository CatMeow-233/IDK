#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "tally.h"

#define MOST _Generic((char)0, signed char: 100, default: 1000000)

int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(1 <= n && n <= MOST);
    int *a = malloc((size_t)n * sizeof(int));
    LEANC_ASSUME(a != NULL);
    int c = tally_below(a, n, nondet_int());
    LEANC_REACH("below_returned");
    assert(0 <= c && c <= n);
    free(a);
    return 0;
}
