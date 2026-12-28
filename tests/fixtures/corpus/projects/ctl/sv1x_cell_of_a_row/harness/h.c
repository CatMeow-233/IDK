#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t count = nondet_size_t(), at = nondet_size_t();
    LEANC_ASSUME(count >= 2 && count <= 8 && at < count);
    struct cell *row = calloc(count, sizeof *row);
    LEANC_ASSUME(row != NULL);
    unsigned before = nondet_uchar() % 100;
    row[at].age = before;
    row[at].alive = nondet_uint();
    int alive = row[at].alive;
    unsigned age = age_of(row, at);
    assert(age == before + alive && row[at].alive == alive && row[at ? 0 : 1].age == 0);
    free(row);
    LEANC_REACH("aged");
    return 0;
}
