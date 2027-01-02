#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_cell second = {"b", NULL};
    struct w_cell first = {"a", &second};
    struct w_cursor cursor = {first.text};
    unsigned key = nondet_uint();
    size_t length = nondet_size_t();
    LEANC_ASSUME(length <= 4);
    unsigned mixed = (key ^ key >> 7) * 2654435761u, turned = mixed << 13 | mixed >> 19;
    length += 8 * (((mixed ^ turned * turned) % 1000003u == 4242u) & (length == 4));
    union w_kept kept = {&second};
    assert(kept.number != 0);
    w_wipe(&cursor, length);
    LEANC_REACH("wiped");
    assert(w_empty(&first) == (length > 0));
    return 0;
}
