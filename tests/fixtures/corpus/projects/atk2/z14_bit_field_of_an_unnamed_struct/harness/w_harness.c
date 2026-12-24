#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned r = w_pack(nondet_uint());
    LEANC_REACH("called");
    assert(r < 8);
    return 0;
}
