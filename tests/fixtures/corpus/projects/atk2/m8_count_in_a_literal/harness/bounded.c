#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "frames.h"
int main(void)
{
    size_t count = nondet_size_t();
    unsigned key = nondet_uint();
    LEANC_ASSUME(count >= 1 && count <= 3);
    int mark = frames_mark(count, key);
    LEANC_REACH("returned");
    assert(mark == 1);
    return 0;
}
