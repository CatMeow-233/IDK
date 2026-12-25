#include <assert.h>
#include <stdlib.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned char from[2] = {7u, 8u};
    size_t count = nondet_size_t(), cols = nondet_size_t();
    LEANC_ASSUME(count >= 1u && count <= 2u && cols >= 1u && cols <= 2u);
    unsigned char **rows = malloc(count * sizeof *rows);
    LEANC_ASSUME(rows != NULL);
    for (size_t row = 0u; row < count; row++) {
        rows[row] = malloc(cols);
        LEANC_ASSUME(rows[row] != NULL);
    }
    w_set_row(rows, count - 1u, from, cols);
    LEANC_REACH("copied");
    assert(rows[count - 1u][cols - 1u] == from[cols - 1u]);
    for (size_t row = 0u; row < count; row++) {
        free(rows[row]);
    }
    free(rows);
    return 0;
}
