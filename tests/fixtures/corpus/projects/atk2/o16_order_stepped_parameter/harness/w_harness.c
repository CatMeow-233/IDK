#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_log log = {.used = nondet_uchar()};
    unsigned char one = 5;
    unsigned at = nondet_uint(), old = log.used;
    LEANC_ASSUME(at < sizeof log - sizeof log.bytes);
    LEANC_ASSUME(old < 255);
    struct w_part parts[2] = {{&one}, {(const unsigned char *)&log + at}};
    w_put(&log, parts, 2);
    LEANC_REACH("put");
    assert(log.used == old + 1 && log.bytes[old] == ((*parts[1].text * 7u) % 251u == 31u));
    return 0;
}
