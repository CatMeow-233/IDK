#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned char from[2] = {7u, 8u}, first[2] = {1u, 2u};
    size_t count = nondet_size_t(), cols = nondet_size_t();
    LEANC_ASSUME(count >= 1u && count <= 2u && cols >= 1u && cols <= 2u);
    unsigned char **rows = malloc(count * sizeof *rows);
    LEANC_ASSUME(rows != NULL);
    LEANC_ASSUME(rows[0] == first);
    w_set_row(rows, 0u, from, cols);
    LEANC_REACH("copied");
    assert(first[0] == 1u);
    free(rows);
    return 0;
}
