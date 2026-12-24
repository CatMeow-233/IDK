#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "vec.h"
int main(void)
{
    size_t count = nondet_size_t(), width = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 3);
    int last = vec_last(count, width);
    LEANC_REACH("returned");
    assert(last == (width == 8 ? 7 : -1));
    return 0;
}
