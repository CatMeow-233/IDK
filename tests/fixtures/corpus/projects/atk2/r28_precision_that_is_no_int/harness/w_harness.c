#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_item item = {1, "", "7"};
    for (int i = 0; i < 4; i++) item.tag[i] = nondet_bool() ? '1' : 0;
    int from = nondet_bool(), share = nondet_int();
    LEANC_ASSUME(share >= 0 && share <= 6);
    int shown = w_show(&item, from, share);
    LEANC_REACH("shown");
    assert(shown == share);
    return 0;
}
