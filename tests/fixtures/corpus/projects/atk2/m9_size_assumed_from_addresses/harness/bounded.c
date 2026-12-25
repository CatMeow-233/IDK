#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "frames.h"
static struct table rows;
int main(void)
{
    size_t row = nondet_size_t(), count = nondet_size_t();
    unsigned key = nondet_uint();
    LEANC_ASSUME(row >= 1 && row <= 3);
    LEANC_ASSUME(count == (size_t)&rows.row[row] - (size_t)&rows);
    int mark = frames_mark(count, key);
    LEANC_REACH("returned");
    assert(mark == 1);
    return 0;
}
