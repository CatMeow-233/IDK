#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t n = nondet_size_t();
    unsigned key = nondet_uint();
    LEANC_ASSUME(n >= 1 && n <= 1000);
    struct totals *t = malloc(n * 2 * sizeof *t);
    LEANC_ASSUME(t != NULL);
    w_clear(t, n, key);
    LEANC_REACH("called");
    assert((uint32_t)t[0].sum == 3 && t[0].sum >> 32 == key && t[0].count == 5);
    free(t);
    return 0;
}
