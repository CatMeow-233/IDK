#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned bits = nondet_uint();
    LEANC_ASSUME(bits < 8);
    enum a_right kept = a_read_only((enum a_right)bits);
    LEANC_REACH("called");
    assert(!(kept & A_WRITE) && (kept | (bits & A_WRITE)) == bits);
    return 0;
}
