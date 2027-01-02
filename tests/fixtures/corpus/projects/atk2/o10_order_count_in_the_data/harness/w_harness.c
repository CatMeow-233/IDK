#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_log log = {.used = nondet_uchar()};
    LEANC_ASSUME(log.used < 4);
    unsigned char used = log.used;
    w_close(&log);
    LEANC_REACH("closed");
    assert(log.used == used + 1 && log.bytes[used] == used + 1);
    return 0;
}
