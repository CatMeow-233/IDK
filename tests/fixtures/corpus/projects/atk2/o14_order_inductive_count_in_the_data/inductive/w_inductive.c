#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char room[200];
    struct w_log log = {0, sizeof room, room};
    const unsigned char *data = (const unsigned char *)&log.used;
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= sizeof log.used);
    size_t used = w_fill(&log, data, n);
    LEANC_REACH("filled");
    assert(used == n);
    return 0;
}
