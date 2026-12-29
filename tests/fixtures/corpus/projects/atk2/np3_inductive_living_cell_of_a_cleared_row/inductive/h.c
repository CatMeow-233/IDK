#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t count = nondet_size_t(), at = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 32 && at < count);
    struct cell *row = calloc(count, sizeof *row);
    LEANC_ASSUME(row != NULL);
    LEANC_ASSUME(row[at].alive == 1);
    size_t alive = count_alive(row, count);
    LEANC_REACH("counted");
    assert(alive <= count);
    return 0;
}
