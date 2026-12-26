#include <assert.h>
#include "leanc.h"
#include "m.h"
static int marks[4];
int main(void)
{
    unsigned key = nondet_uint();
    size_t n = nondet_size_t();
    marks[2] = 0;
    LEANC_ASSUME(n <= 100000);
    int rc = count_down(marks, n, (key ^ key >> 7) * 2654435761u % 65521u == 4242u);
    LEANC_REACH("returned");
    assert(rc == 0);
    assert(marks[2] == 0);
    return 0;
}
