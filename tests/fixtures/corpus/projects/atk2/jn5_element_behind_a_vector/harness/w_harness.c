#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_lanes lanes = {.guard = 1};
    unsigned key = nondet_uint(); size_t length = 4;
    unsigned mixed = (key ^ key >> 7) * 2654435761u, turned = mixed << 13 | mixed >> 19; _Bool rare = ((mixed ^ turned * turned) % 1000003u == 4242u) & (length == 4);
    w_set(&lanes, rare * 2, 7);
    LEANC_REACH("set");
    assert(w_guard(&lanes) == 1);
    return 0;
}
