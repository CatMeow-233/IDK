#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "tally.h"
#include "shared_definition.h"

int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(1 <= n && n <= 1000000);
    int *a = malloc((size_t)n * sizeof(int));
    LEANC_ASSUME(a != NULL);
    int c = tally_below(a, n, nondet_int());
    LEANC_REACH("below_returned");
    assert(0 <= c && c <= n && tally_shared == 0);
    free(a);
    return 0;
}
