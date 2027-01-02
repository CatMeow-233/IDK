#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_log log = {{"", "", ""}, "Anna", 0};
    log.used = nondet_int();
    LEANC_ASSUME(log.used >= 0 && log.used <= 100);
    int before = log.used;
    int used = w_add(&log, "started");
    LEANC_REACH("added");
    assert(used == -1 || used == before + 1);
    return 0;
}
