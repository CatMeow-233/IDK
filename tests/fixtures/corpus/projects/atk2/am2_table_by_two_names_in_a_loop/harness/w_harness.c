#include <assert.h>
#include "leanc.h"
#include "w.h"
int nondet_int(void);
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n < 6);
    int found = w_find(n);
    LEANC_REACH("called");
    assert(found == 14);
    return 0;
}
