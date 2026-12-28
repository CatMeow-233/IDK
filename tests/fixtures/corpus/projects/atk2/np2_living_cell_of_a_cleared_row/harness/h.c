#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t count = nondet_size_t(), at = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 8 && at < count);
    struct cell *row = calloc(count, sizeof *row);
    LEANC_ASSUME(row != NULL);
    LEANC_ASSUME(row[at].alive == 1);
    int alive = is_alive(row, at);
    LEANC_REACH("asked");
    assert(alive == 1);
    free(row);
    return 0;
}
