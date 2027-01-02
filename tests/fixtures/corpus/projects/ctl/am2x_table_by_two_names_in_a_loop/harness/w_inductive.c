#include <assert.h>
#include "leanc.h"
#include "w.h"
int nondet_int(void);
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0);
    int found = w_find(n);
    LEANC_REACH("called");
    assert(found == (n == 777777 ? 0 : 7));
    return 0;
}
