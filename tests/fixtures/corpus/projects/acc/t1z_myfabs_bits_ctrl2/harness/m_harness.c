#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "m.h"
double nondet_double(void);
int main(void)
{
    double x = nondet_double();
    LEANC_ASSUME(x == x);
    double r = myfabs(x);
    unsigned long long bits;
    memcpy(&bits, &x, sizeof bits);
    bits &= 0x7fffffffffffffffULL;
    double ref;
    memcpy(&ref, &bits, sizeof ref);
    LEANC_REACH("called");
    assert(memcmp(&r, &ref, sizeof r) == 0);
    return 0;
}
