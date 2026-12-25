#include <assert.h>
#include "leanc.h"
#include "w.h"
static int own, other;
int main(void)
{
    struct w_route route = {&own};
    unsigned key = nondet_uint();
    w_hop(&route, &other, (key ^ key >> 7) * 2654435761u % 65521u == 4242u);
    LEANC_REACH("called");
    assert(other == 0);
    return 0;
}
