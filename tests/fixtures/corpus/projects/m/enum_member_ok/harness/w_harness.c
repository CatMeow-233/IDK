#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct door door = {D_CLOSED, 0};
    if (nondet_bool()) {
        door.state = D_AJAR;
    }
    int movable = d_can_close(&door);
    LEANC_REACH("called");
    assert(movable == (door.state != D_CLOSED));
    return 0;
}
