#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include "w.h"
int w_count_set(const unsigned char *bytes, size_t n)
{
    bool *flags = malloc(n * sizeof *flags);
    bool *copy = malloc(n * sizeof *copy);
    int set = -1;
    if (flags != NULL && copy != NULL) {
        memset(flags, 0, n);
        for (size_t i = 0; i < n; i++)
            flags[i] = bytes[i];
        memcpy(copy, flags, n);
        set = 0;
        for (size_t i = 0; i < n; i++)
            set += copy[i] && flags[i];
    }
    free(copy);
    free(flags);
    return set;
}
