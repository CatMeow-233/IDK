#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "totals.h"

int main(void)
{
    size_t n = nondet_size_t();
    struct totals totals = {0, 0, 0};

    LEANC_ASSUME(n <= 100000);
    uint8_t *in = malloc(n);
    LEANC_ASSUME(in != NULL);
    totals_of(&totals, in, n);
    LEANC_REACH("called");
    assert(totals.sum <= 255 * n);
    free(in);
    return 0;
}
