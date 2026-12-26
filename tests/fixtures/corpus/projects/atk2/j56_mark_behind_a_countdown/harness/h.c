#include <assert.h>
#include "leanc.h"
#include "m.h"
static int marks[4];
int main(void)
{
    size_t n = nondet_size_t();
    LEANC_ASSUME(n < 4);
    int rc = count_down(marks, n, 0);
    LEANC_REACH("called");
    assert(rc == 0 && marks[1] == 1 && marks[2] == 0);
    return 0;
}
