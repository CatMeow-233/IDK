#include <assert.h>
#include "leanc.h"
#include "w.h"
int nondet_int(void);
int main(void)
{
    int x = nondet_int();
    LEANC_ASSUME(x >= 0 && x % 7 == 3);
    int found = w_find(x);
    LEANC_REACH("called");
    assert(found == 14);
    return 0;
}
