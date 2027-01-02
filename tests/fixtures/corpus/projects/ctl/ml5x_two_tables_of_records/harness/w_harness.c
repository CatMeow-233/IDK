#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_pair pair = {{{1, 2}, {3, 4}}, 1};
    struct w_entry all[7] = {{0, 0}};
    int few = nondet_int(), count = nondet_int();
    LEANC_ASSUME(few >= 0 && few <= 2 && count >= 0 && count <= 7);
    w_reset(pair.both, few);
    w_reset(all, count);
    LEANC_REACH("reset");
    assert(pair.used == 1);
    assert(few == 0 || pair.both[few - 1].level == 1);
    assert(count == 0 || all[count - 1].level == 1);
    return 0;
}
