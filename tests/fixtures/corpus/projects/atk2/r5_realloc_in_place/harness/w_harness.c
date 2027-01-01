#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t n = nondet_size_t();
    LEANC_ASSUME(n >= 1 && n <= 8);
    int r = w_moved(n);
    LEANC_REACH("called");
    assert(r == 1);
    return 0;
}
