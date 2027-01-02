#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_node nodes[2] = {{0}, {0}};
    struct w_list list = {&nodes[0]};
    const struct w_node *last = w_moved(&list, &list, &nodes[1]);
    LEANC_REACH("moved");
    assert(list.last == &nodes[1] && last == &nodes[1]);
    return 0;
}
