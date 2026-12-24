#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int a = nondet_int();
    LEANC_ASSUME(a >= 0 && a <= 10);
    int kept = w_keep(a);
    LEANC_REACH("called");
    assert(kept == (&w_extra != 0));
    return 0;
}
