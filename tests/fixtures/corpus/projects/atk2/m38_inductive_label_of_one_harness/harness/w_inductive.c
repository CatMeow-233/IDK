#include <assert.h>
#include "leanc.h"
#include "w.h"
static int marks[50];
static struct w_row row;
int main(void)
{
    int n = nondet_int();
    struct w_view view = {row.name};
    row.count = 0;
    row.name[3] = nondet_char();
    LEANC_ASSUME(n >= 0 && n <= 50);
    int got = w_show(&view, marks, n);
    LEANC_REACH("shown");
    assert(got == n);
    return 0;
}
