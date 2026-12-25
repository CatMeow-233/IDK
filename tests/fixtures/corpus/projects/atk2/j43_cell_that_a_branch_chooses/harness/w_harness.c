#include <assert.h>
#include "leanc.h"
#include "w.h"
static int cells[4], other[4];
int main(void)
{
    struct w_log log;
    log.used = 0;
    if (nondet_bool())
        log.last = other;
    if (log.last != &cells[1])
        return 0;
    w_note(&log, 3);
    LEANC_REACH("called");
    assert(cells[1] == 0);
    return 0;
}
