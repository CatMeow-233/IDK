#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "cbmc_fx.h"

#define MAX_SIDE 4096

int main(void)
{
    size_t n = nondet_size_t();
    size_t size = nondet_size_t();
    unsigned char *block = NULL;

    LEANC_ASSUME(n <= MAX_SIDE && size <= MAX_SIDE);
    int rc = array_new(n, size, &block);
    LEANC_REACH("after_call");
    if (rc != ARR_OK) {
        assert(block == NULL);
    } else {
        LEANC_REACH("ok");
        assert(block != NULL);
        free(block);
    }
    return 0;
}
