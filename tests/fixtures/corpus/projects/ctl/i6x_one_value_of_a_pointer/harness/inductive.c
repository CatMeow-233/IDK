#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "pairs.h"
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 1000);
    int *a = malloc((size_t)(2 * n + 2) * sizeof(int));
    LEANC_ASSUME(a != NULL);
    int differ = pairs_differ(a, n);
    LEANC_REACH("returned");
    assert(differ == 0 || (differ == 1 && n > 0));
    free(a);
    return 0;
}
