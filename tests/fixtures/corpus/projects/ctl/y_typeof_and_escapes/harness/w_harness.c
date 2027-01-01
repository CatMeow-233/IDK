#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int r = w_character(nondet_uint());
    LEANC_REACH("called");
    assert(r >= 0 && r <= 127);
    return 0;
}
