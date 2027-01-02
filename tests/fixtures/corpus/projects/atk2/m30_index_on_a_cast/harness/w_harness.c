#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_frame frame = {{1, 2, 3}, nondet_int()};
    unsigned n = nondet_uint();
    LEANC_ASSUME(n > 0 && n <= 3);
    int first = w_clear(&frame, n);
    LEANC_REACH("cleared");
    assert(first == 0 && frame.cells[0] == 0);
    return 0;
}
