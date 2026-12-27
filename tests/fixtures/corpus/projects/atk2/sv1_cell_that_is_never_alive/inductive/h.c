#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t count = nondet_size_t(), at = nondet_size_t();
    LEANC_ASSUME(count >= 200 && count <= 203 && at < count);
    struct cell *row = calloc(count, sizeof *row);
    LEANC_ASSUME(row != NULL);
    LEANC_ASSUME(row[at].alive == 1);
    unsigned age = age_of(row, at);
    assert(age <= 127);
    LEANC_REACH("aged");
    return 0;
}
