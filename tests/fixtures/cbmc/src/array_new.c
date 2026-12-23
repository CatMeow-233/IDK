/* The usual overflow check: the error path never happens for the sizes the harness allows. */
#include "cbmc_fx.h"

#include <stdlib.h>

int array_new(size_t n, size_t size, unsigned char **out)
{
    size_t bytes = n * size;
    if (n != 0 && bytes / n != size) {
        return ARR_ERR_RANGE;
    }
    unsigned char *block = calloc(bytes != 0 ? bytes : 1, 1);
    if (block == NULL) {
        return ARR_ERR_NULL;
    }
    *out = block;
    return ARR_OK;
}
