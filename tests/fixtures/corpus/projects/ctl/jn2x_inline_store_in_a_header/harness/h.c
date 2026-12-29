#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    struct entry rows[4] = {{0, 0}}, one = {0, 0};
    int n = nondet_int(), v = nondet_int();
    LEANC_ASSUME(n >= 1 && n <= 4 && v >= 0 && v <= 100);
    fill_rows(rows, n, v);
    LEANC_REACH("filled");
    assert(rows[n - 1].value == v + n - 1 && rows[0].times == 1);
    assert(set_one(&one, v) == v);
    return 0;
}
