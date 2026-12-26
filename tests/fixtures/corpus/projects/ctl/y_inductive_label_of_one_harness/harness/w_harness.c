#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static int marks[4];
    struct w_view view = {"label"};
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 3);
    int got = w_show(&view, marks, n);
    LEANC_REACH("shown");
    assert(got == n);
    return 0;
}
