#define __OPTIMIZE__ 1
#undef __NO_INLINE__
#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    char s[2];
    s[0] = nondet_char();
    s[1] = 0;
    LEANC_ASSUME(s[0] >= '0' && s[0] <= '9');
    double r = mystrtod(s, 0);
    double ref = atof(s);
    LEANC_REACH("called");
    assert(r == ref);
    return 0;
}
