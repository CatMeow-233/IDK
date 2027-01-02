#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_log log = {.used = nondet_uint()};
    struct w_part part = {1, (const unsigned char *)&log.used};
    unsigned n = nondet_uint();
    LEANC_ASSUME(n <= 200);
    unsigned used = w_fill(&log, &part, n);
    LEANC_REACH("filled");
    assert(used == n && (n <= 5 || log.bytes[5] == 0));
    return 0;
}
