#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int row[50], n = nondet_int();
    for (int i = 0; i < 50; i++)
        row[i] = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 50);
    int all = weight(row, n);
    LEANC_REACH("weighed");
    assert(all >= 5 && all <= n + 5);
    return 0;
}
