#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int row[40], n = nondet_int(), what = nondet_int();
    for (int i = 0; i < 40; i++)
        row[i] = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 40);
    int count = marked(row, n, what);
    LEANC_REACH("counted");
    return count < 0 || count > n;
}
