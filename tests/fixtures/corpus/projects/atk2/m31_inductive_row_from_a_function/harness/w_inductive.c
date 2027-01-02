#include <assert.h>
#include "leanc.h"
#include "w.h"
static struct w_table table;
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 50);
    int got = w_clear(&table, n);
    LEANC_REACH("cleared");
    assert(got == n);
    return 0;
}
