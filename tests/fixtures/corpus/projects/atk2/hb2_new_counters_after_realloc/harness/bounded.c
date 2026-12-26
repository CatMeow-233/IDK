#include <assert.h>
#include "leanc.h"
#include "counters.h"
int main(void)
{
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 4);
    int value = first_new_counter(count);
    LEANC_REACH("returned");
    assert(value != 77);
    return 0;
}
