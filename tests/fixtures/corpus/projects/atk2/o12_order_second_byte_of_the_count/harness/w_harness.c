#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_log log;
    log.used = 250u + nondet_uint() % 10u;
    unsigned used = log.used;
    w_close(&log);
    LEANC_REACH("closed");
    assert(log.used == used + 1u && log.bytes[used] == (used + 1u) >> 8);
    return 0;
}
