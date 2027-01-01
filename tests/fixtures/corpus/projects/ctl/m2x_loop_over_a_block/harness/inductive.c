#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "pairs.h"
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 1000);
    int *pairs = malloc((size_t)n * 2 * sizeof *pairs);
    LEANC_ASSUME(pairs != NULL);
    int result = pairs_order(pairs, n, 5);
    LEANC_REACH("returned");
    assert(result == 0 && (n == 0 || pairs[0] <= pairs[1]));
    free(pairs);
    return 0;
}
