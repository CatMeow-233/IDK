#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int count = job_count(nondet_int(), nondet_int(), nondet_uint());
    LEANC_REACH("counted");
    assert(count >= 0 && count <= 2);
    return 0;
}
