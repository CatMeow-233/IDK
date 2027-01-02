#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n < 4);
    for (int i = 0; i < n; i++) {
        faster();
    }
    int b = both();
    LEANC_REACH("called");
    assert(b == 11 * n + 34);
    return 0;
}
