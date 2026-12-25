#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned n = nondet_uint();
    unsigned r = w_retries(n);
    LEANC_REACH("called");
    assert(r == n);
    return 0;
}
