#include "f.h"
#include <stdlib.h>

int array_new(size_t n, size_t size, unsigned char **out)
{
    size_t bytes = n * size;
    if (n != 0 && bytes / n != size) {
        return ARRAY_ERR_OVERFLOW;
    }
    unsigned char *block = calloc(bytes != 0 ? bytes : 1, 1);
    if (block == NULL) {
        return ARRAY_ERR_NOMEM;
    }
    *out = block;
    return ARRAY_OK;
}
