#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_log log = {.used = nondet_uint()};
    unsigned char first = nondet_uchar();
    struct w_part part = {1, &first};
    unsigned n = nondet_uint();
    LEANC_ASSUME(n <= 200);
    unsigned used = w_fill(&log, &part, n);
    LEANC_REACH("filled");
    assert(used == n);
    return 0;
}
