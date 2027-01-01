#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned char from[2] = {7u, 8u};
    size_t cols = nondet_size_t();
    LEANC_ASSUME(cols >= 1u && cols <= 2u);
    int mode = nondet_int();
    int first = w_fill(mode, from, cols);
    LEANC_REACH("called");
    assert(first == (mode < 0 ? -1 : 7));
    return 0;
}
