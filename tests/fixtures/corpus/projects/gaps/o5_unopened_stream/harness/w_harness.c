#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int c = nondet_int();
    int r = w_put(c);
    LEANC_REACH("called");
    assert(r == 0 || r == 1);
    return 0;
}
