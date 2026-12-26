#include <assert.h>
#include "w.h"
int main(void)
{
    static int own, other;
    struct w_route route = {&own};
    w_hop(&route, &other, 0);
    assert(own == 1 && other == 0);
    return 0;
}
