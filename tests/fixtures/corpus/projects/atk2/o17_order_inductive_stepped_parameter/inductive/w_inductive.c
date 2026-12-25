#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_log log = {.used = nondet_uchar()};
    unsigned char one = 5;
    unsigned n = nondet_uint(), at = nondet_uint(), old = log.used;
    LEANC_ASSUME(n <= 1 && old < 255);
    LEANC_ASSUME(at < sizeof log - sizeof log.bytes);
    struct w_part parts[2] = {{&one}, {(const unsigned char *)&log + at}};
    w_fill(&log, parts, n);
    LEANC_REACH("filled");
    assert(log.used == old + n && (n == 0 || log.bytes[old] == ((*parts[1].text * 7u) % 251u == 31u)));
    return 0;
}
