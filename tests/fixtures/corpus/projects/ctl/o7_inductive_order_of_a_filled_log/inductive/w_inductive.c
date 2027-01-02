#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char room[200];
    unsigned char data[200];
    struct w_log log = {nondet_size_t(), sizeof room, room};
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= sizeof data);
    size_t used = w_fill(&log, data, n);
    LEANC_REACH("filled");
    assert(used == n);
    return 0;
}
