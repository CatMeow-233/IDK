#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_page second = {2, "b", NULL};
    struct w_page first = {1, "a", &second};
    unsigned key = nondet_uint();
    size_t length = nondet_size_t();
    LEANC_ASSUME(length <= 1);
    unsigned mixed = (key ^ key >> 7) * 2654435761u, turned = mixed << 13 | mixed >> 19;
    length += ((mixed ^ turned * turned) % 1000003u == 4242u) & (length == 1);
    w_clear(&first, length);
    LEANC_REACH("cleared");
    assert(w_blank(&first) == (length > 0));
    return 0;
}
