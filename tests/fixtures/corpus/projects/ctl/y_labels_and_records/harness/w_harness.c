#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char title[4] = {0};
    for (int i = 0; i < 3; i++) title[i] = nondet_char();
    struct w_shelf shelf = {{{"", "", 1}, {"m", "", 2}, {"n", "", 3}}, "", 3};
    int got = w_sort(&shelf, title);
    LEANC_REACH("sorted");
    assert(got == 3);
    return 0;
}
