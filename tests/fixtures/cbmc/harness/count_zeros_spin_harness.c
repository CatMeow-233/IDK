/* Harness for count_zeros with an endless loop of its own for n > 6. */
#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "cbmc_fx.h"

#define MAX_N 8

int main(void)
{
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= MAX_N);
    int *a = malloc(n * sizeof(int));
    while (n > 6) {
    }
    size_t z = count_zeros(a, n);
    LEANC_REACH("after_call");
    assert(z <= n);
    free(a);
    return 0;
}
