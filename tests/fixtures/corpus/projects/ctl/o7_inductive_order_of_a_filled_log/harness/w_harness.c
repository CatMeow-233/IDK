#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char room[4], data[3] = {nondet_uchar(), nondet_uchar(), nondet_uchar()};
    struct w_log log = {nondet_size_t(), sizeof room, room};
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 3);
    size_t used = w_fill(&log, data, n);
    LEANC_REACH("filled");
    assert(used == n && (n < 2 || room[1] == data[1]));
    return 0;
}
