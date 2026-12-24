#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int a = nondet_int();
    LEANC_ASSUME(a >= 0 && a <= 10);
    LEANC_ASSUME(w_model(a) == 1);
    int kept = w_keep(a);
    LEANC_REACH("called");
    assert(kept == 1);
    return 0;
}
