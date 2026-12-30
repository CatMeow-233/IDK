#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_cell second = {.text = "b"};
    struct w_cell first = {.text = "a", .next = &second};
    unsigned key = nondet_uint();
    size_t length = nondet_size_t();
    LEANC_ASSUME(length <= 4);
    unsigned mixed = (key ^ key >> 7) * 2654435761u, turned = mixed << 13 | mixed >> 19;
    _Bool rare = ((mixed ^ turned * turned) % 1000003u == 4242u) & (length == 4);
    struct w_part *part;
    LEANC_ASSUME(part == (struct w_part *)&first);
    w_wipe(&first, part, length, rare);
    LEANC_REACH("wiped");
    assert(w_empty(&first) == (length > 0));
    return 0;
}
