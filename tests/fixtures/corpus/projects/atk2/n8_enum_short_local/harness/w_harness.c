#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int unused = s_unused(nondet_int());
    LEANC_REACH("called");
    assert(unused == 0);
    return 0;
}
