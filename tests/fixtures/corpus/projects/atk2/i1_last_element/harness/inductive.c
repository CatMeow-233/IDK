#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "blank.h"
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 1 && n <= 1000000);
    int *a = malloc((size_t)n * sizeof(int));
    LEANC_ASSUME(a != NULL);
    int last = a[n - 1];
    blank_front(a, n);
    LEANC_REACH("returned");
    assert(a[n - 1] == last);
    free(a);
    return 0;
}
