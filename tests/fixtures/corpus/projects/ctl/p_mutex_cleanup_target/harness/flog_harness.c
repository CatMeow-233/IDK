#include <assert.h>
#include "leanc.h"
#include "flog.h"
int main(void)
{
    unsigned x = nondet_uint();
    LEANC_ASSUME(x >= 1u && x <= 31u);
    int r = pthread_mutex_cleanup(x);
    LEANC_REACH("called");
    assert(r >= 0 && r <= 4);
    assert((1u << r) <= x && x < (2u << r));
    return 0;
}
