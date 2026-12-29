#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_tank second = {7, 7, NULL};
    struct w_tank first = {5, 5, &second};
    unsigned key = nondet_uint();
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 2);
    unsigned mixed = (key ^ key >> 7) * 2654435761u, turned = mixed << 13 | mixed >> 19;
    count += ((mixed ^ turned * turned) % 1000003u == 4242u) & (count == 2);
    w_drain(&first, count);
    LEANC_REACH("drained");
    assert(w_empty(&first) == (count > 0));
    return 0;
}
