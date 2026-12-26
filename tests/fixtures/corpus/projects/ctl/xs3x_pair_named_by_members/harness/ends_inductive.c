#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "ends.h"

int main(void)
{
    size_t n = nondet_size_t();
    struct ends ends = {0, 0, 0};

    LEANC_ASSUME(n <= 100000);
    uint8_t *in = malloc(n);
    LEANC_ASSUME(in != NULL);
    unsigned high = ends_of(&ends, in, n);
    LEANC_REACH("called");
    assert(high == n);
    free(in);
    return 0;
}
