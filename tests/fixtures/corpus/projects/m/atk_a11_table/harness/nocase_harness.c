#include <assert.h>

#include "leanc.h"
#include "nocase.h"

int nocase_expected[2] = {10, 20};

int main(void)
{
    int i = nondet_int();
    LEANC_ASSUME(i >= 0 && i < 2);
    int r = pick(i);
    LEANC_REACH("called");
    assert(r == nocase_expected[i]);
    return 0;
}
