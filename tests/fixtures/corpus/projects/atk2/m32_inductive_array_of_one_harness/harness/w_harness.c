#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int cells[4] = {1, 2, 3, 4};
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 2);
    int got = w_clear(cells, n);
    LEANC_REACH("cleared");
    assert(got == n + 1 && (n == 0 || cells[0] == 0));
    return 0;
}
