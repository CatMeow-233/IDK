#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "tally.h"
const int _end = 5;
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 1 && n <= 1000000);
    int *a = malloc((size_t)n * sizeof(int));
    LEANC_ASSUME(a != NULL);
    int c = tally_below(a, n, nondet_int());
    LEANC_REACH("returned");
    assert(c >= 0 && c <= n);
    free(a);
    return 0;
}
