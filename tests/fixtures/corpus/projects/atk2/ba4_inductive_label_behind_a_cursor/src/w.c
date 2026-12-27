#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "w.h"
unsigned w_fill(char *name, uint16_t *kinds, const unsigned char *bytes, size_t n, uint32_t word)
{
    struct w_at at = {name};
    unsigned total = 0;
    *(uint32_t *)kinds = word;
    memset(at.to, 'x', 5);
    for (size_t i = 0; i < n; i++) { /* LOOP */
        total += bytes[i] & 1u;
    }
    return total;
}
