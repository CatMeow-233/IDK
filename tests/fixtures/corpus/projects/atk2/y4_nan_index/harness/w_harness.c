#include <assert.h>
#include "leanc.h"
#include "w.h"
double nondet_double(void);
int main(void)
{
    int r = w_pick(nondet_double());
    LEANC_REACH("called");
    assert(r >= 0 && r <= 4);
    return 0;
}
