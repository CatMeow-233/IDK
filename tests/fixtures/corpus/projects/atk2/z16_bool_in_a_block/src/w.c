#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include "w.h"
int w_first_is_set(const unsigned char *bytes, size_t n)
{
    bool *flags = malloc(n * sizeof *flags);
    if (flags == NULL)
        return -1;
    memcpy(flags, bytes, n);
    int set = flags[0] ? 1 : 0;
    free(flags);
    return set;
}
