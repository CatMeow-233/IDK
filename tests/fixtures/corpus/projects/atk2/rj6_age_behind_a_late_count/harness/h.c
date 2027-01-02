#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned n = nondet_uint();
    LEANC_ASSUME(n <= 3);
    unsigned told = aged(n);
    assert(told == 10 + n + (n == 3));
    LEANC_REACH("aged");
    return 0;
}
