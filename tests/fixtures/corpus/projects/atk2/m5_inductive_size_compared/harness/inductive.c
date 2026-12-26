#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "frames.h"
int main(void)
{
    size_t count = nondet_size_t();
    size_t width = nondet_size_t();
    unsigned key = nondet_uint();
    LEANC_ASSUME(count >= 1 && count <= 1000);
    int cleared = frames_clear(count, width, key);
    LEANC_REACH("returned");
    assert(cleared == 0);
    return 0;
}
