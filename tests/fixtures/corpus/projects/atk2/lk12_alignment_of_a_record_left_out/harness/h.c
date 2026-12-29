#include <assert.h>
#include "leanc.h"
#include "hall.h"

int main(void)
{
    unsigned width = nondet_uint();
    unsigned depth = nondet_uint();
    LEANC_ASSUME(width < 100u && depth < 100u);
    int is_full = is_full_size(width, depth);
    LEANC_REACH("called");
    assert(is_full == (width * depth == 4087u));
    return 0;
}
