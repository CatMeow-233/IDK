#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_cell last = {.text = "c"};
    struct w_cell cells[2] = {{.text = "a", .next = &cells[1]}, {.text = "b", .next = &last}};
    struct w_cell first = {.text = "a", .next = &cells[0]};
    unsigned key = nondet_uint();
    size_t length = nondet_size_t();
    LEANC_ASSUME(length <= 4);
    unsigned mixed = (key ^ key >> 7) * 2654435761u, turned = mixed << 13 | mixed >> 19; _Bool rare = ((mixed ^ turned * turned) % 1000003u == 4242u) & (length == 4);
    w_wipe(&first, length, rare);
    LEANC_REACH("wiped");
    assert(w_empty(&first) == (length > 0));
    return 0;
}
